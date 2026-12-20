/**
 * LifeLane — Traffic Signal Roadside Controller (ESP32 + SX1278 LoRa + 4-Way Rig)
 *
 * Security & Safety Rules enforced at the edge:
 *   1. Known-device allowlist + per-unit HMAC-SHA256 keys (rejects spoofed RF beacons)
 *   2. Monotonic nonce replay protection (rejects captured/replayed packets)
 *   3. Control-room policy sync (active_dispatch / revoked / manual override) every 10 s; fail-closed until first success
 *   4. Haversine 100 m geofence + 30 deg lane match + 45 deg heading-away + speed > 5 km/h
 *   5. Fail-safe state machine: Amber (3s) -> All-Red (2s) -> Emergency Green
 *   6. Watchdog auto-revert if beacon stops arriving or max hold (45s) expires;
 *      simultaneous units wait in a small FCFS queue promoted via amber clearance
 *
 * EDGE_ALLOW_UNSYNCED=1 bypasses rule 3 for offline demos (documented escape hatch).
 */
#include <Arduino.h>
#include <SPI.h>
#include <LoRa.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <math.h>
#include "mbedtls/md.h"
#include "config.h"

enum Lane { LANE_N = 0, LANE_E = 1, LANE_S = 2, LANE_W = 3 };
enum PhaseState {
  ST_NORMAL_GREEN,
  ST_NORMAL_AMBER,
  ST_NORMAL_ALL_RED,
  ST_PREEMPT_AMBER,
  ST_PREEMPT_ALL_RED,
  ST_PREEMPT_GREEN
};

static constexpr size_t UNIT_COUNT = sizeof(AUTH_KEYS) / sizeof(AUTH_KEYS[0]);
static constexpr double HEADING_AWAY_MIN_DIST_M = 12.0;

struct UnitPolicy {
  bool activeDispatch;
  bool revoked;
};

static PhaseState g_state = ST_NORMAL_GREEN;
static int g_activeLane = LANE_N;
static int g_pendingLane = LANE_N;
static unsigned long g_stateEnteredMs = 0;
static unsigned long g_lastValidBeaconMs = 0;
// Per-unit replay state: a low nonce from one ambulance must not block another
// (matches the backend's last_nonce[amb_id] semantics). Loaded from NVS at boot
// so a signal reboot does not reopen the replay window; re-persisted whenever
// the accepted nonce advances >= 64 past the stored value (bounded flash wear).
static uint32_t g_lastNonce[UNIT_COUNT];
static uint32_t g_persistedNonce[UNIT_COUNT];
static Preferences g_prefs;

// Edge FCFS queue for simultaneous ambulances (mirrors the backend queue).
struct QueueEntry {
  int unitIdx;
  int lane;
  unsigned long lastBeaconMs;
};
static QueueEntry g_queue[UNIT_COUNT];
static size_t g_queueCount = 0;
static int g_preemptUnit = -1;  // AUTH_KEYS index holding preemption; -1 = none

// Zero-initialized: no unit is dispatchable until a policy sync says otherwise.
static UnitPolicy g_unitPolicy[UNIT_COUNT];
static bool g_policySynced = false;
static bool g_manualOverride = false;
static bool g_policyPollPending = true;
static unsigned long g_lastPolicySyncMs = 0;

static double haversineMeters(double lat1, double lon1, double lat2, double lon2) {
  constexpr double R = 6371000.0;
  const double dLat = (lat2 - lat1) * DEG_TO_RAD;
  const double dLon = (lon2 - lon1) * DEG_TO_RAD;
  const double a = sin(dLat / 2.0) * sin(dLat / 2.0) +
                   cos(lat1 * DEG_TO_RAD) * cos(lat2 * DEG_TO_RAD) *
                   sin(dLon / 2.0) * sin(dLon / 2.0);
  return R * 2.0 * atan2(sqrt(a), sqrt(1.0 - a));
}

static float angularDiffDeg(float a, float b) {
  float d = fmodf(fabsf(a - b), 360.0f);
  return d > 180.0f ? 360.0f - d : d;
}

// Forward compass bearing (0=N, 90=E) from the beacon position to the junction.
static double bearingToJunctionDeg(double lat1, double lon1, double lat2, double lon2) {
  const double p1 = lat1 * DEG_TO_RAD;
  const double p2 = lat2 * DEG_TO_RAD;
  const double dLon = (lon2 - lon1) * DEG_TO_RAD;
  const double y = sin(dLon) * cos(p2);
  const double x = cos(p1) * sin(p2) - sin(p1) * cos(p2) * cos(dLon);
  double b = atan2(y, x) * RAD_TO_DEG;
  if (b < 0.0) b += 360.0;
  return b;
}

// Heading -> approach direction (e.g., heading 0 deg = driving North = arriving on South approach)
static int headingToLane(float headingDeg) {
  if (angularDiffDeg(headingDeg, 0.0f)   <= HEADING_TOL_DEG) return LANE_S;
  if (angularDiffDeg(headingDeg, 90.0f)  <= HEADING_TOL_DEG) return LANE_W;
  if (angularDiffDeg(headingDeg, 180.0f) <= HEADING_TOL_DEG) return LANE_N;
  if (angularDiffDeg(headingDeg, 270.0f) <= HEADING_TOL_DEG) return LANE_E;
  return -1;
}

static int lookupUnitIndex(const char* ambId) {
  for (size_t i = 0; i < UNIT_COUNT; ++i) {
    if (strcmp(ambId, AUTH_KEYS[i].ambId) == 0) return static_cast<int>(i);
  }
  return -1;
}

static String computeHmacHex(const String& payload, const char* secret) {
  byte hmacOut[32];
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
  mbedtls_md_hmac_starts(&ctx, reinterpret_cast<const unsigned char*>(secret), strlen(secret));
  mbedtls_md_hmac_update(&ctx, reinterpret_cast<const unsigned char*>(payload.c_str()), payload.length());
  mbedtls_md_hmac_finish(&ctx, hmacOut);
  mbedtls_md_free(&ctx);

  char hex[65];
  for (int i = 0; i < 32; ++i) sprintf(hex + (i * 2), "%02x", hmacOut[i]);
  hex[64] = '\0';
  return String(hex);
}

// Pull the control-room allow/deny state. A failed poll keeps the last known
// policy; g_policySynced only ever flips to true after a valid response.
static void syncPolicy() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[POLICY] Wi-Fi not connected; sync skipped (stays fail-closed until first success).");
    return;
  }

  HTTPClient http;
  http.setTimeout(800);
  http.begin(POLICY_URL);
  const int code = http.GET();
  if (code != 200) {
    Serial.printf("[POLICY] GET failed (HTTP %d)\n", code);
    http.end();
    return;
  }

  const String payload = http.getString();
  http.end();

  JsonDocument doc;
  if (deserializeJson(doc, payload) != DeserializationError::Ok) {
    Serial.println("[POLICY] Invalid JSON response");
    return;
  }
  JsonObject devices = doc["devices"];
  if (devices.isNull()) {
    Serial.println("[POLICY] Response missing 'devices' object");
    return;
  }

  for (size_t i = 0; i < UNIT_COUNT; ++i) {
    JsonObject unit = devices[AUTH_KEYS[i].ambId];
    bool active = false;
    bool revoked = false;
    if (!unit.isNull()) {
      active = unit["active_dispatch"] | false;
      revoked = unit["revoked"] | false;
    }
    g_unitPolicy[i].activeDispatch = active;
    g_unitPolicy[i].revoked = revoked;
  }

  // A control-room "Force Normal" hold must also block the offline fast path.
  JsonObject junctions = doc["junctions"];
  JsonObject thisJunction;
  if (!junctions.isNull()) {
    thisJunction = junctions[JUNCTION_ID];
  }
  g_manualOverride = thisJunction.isNull() ? false : (thisJunction["manual_override"] | false);

  g_policySynced = true;
  Serial.println("[POLICY] Synced active_dispatch / revoked / manual_override from control room.");
}

static void renderLights(int lane, char color) {
  for (int i = 0; i < 4; ++i) {
    const bool isTarget = (i == lane);
    digitalWrite(LED_RED[i],   (isTarget && color != 'R') ? LOW : HIGH);
    digitalWrite(LED_AMBER[i], (isTarget && color == 'Y') ? HIGH : LOW);
    digitalWrite(LED_GREEN[i], (isTarget && color == 'G') ? HIGH : LOW);
  }
}

static void transitionTo(PhaseState next) {
  g_state = next;
  g_stateEnteredMs = millis();
}

// Add (or refresh) a unit in the FCFS queue; one slot per unit by construction.
static void queueTouch(int unitIdx, int lane) {
  for (size_t i = 0; i < g_queueCount; ++i) {
    if (g_queue[i].unitIdx == unitIdx) {
      g_queue[i].lane = lane;
      g_queue[i].lastBeaconMs = millis();
      return;
    }
  }
  if (g_queueCount < UNIT_COUNT) {
    g_queue[g_queueCount++] = QueueEntry{unitIdx, lane, millis()};
  }
}

// Pop the oldest live entry; entries silent for >15 s are dropped first.
static bool queuePollNext(int* unitIdxOut, int* laneOut) {
  size_t write = 0;
  for (size_t i = 0; i < g_queueCount; ++i) {
    if (millis() - g_queue[i].lastBeaconMs <= 15000UL) {
      g_queue[write++] = g_queue[i];
    }
  }
  g_queueCount = write;
  if (g_queueCount == 0) return false;
  *unitIdxOut = g_queue[0].unitIdx;
  *laneOut = g_queue[0].lane;
  for (size_t i = 1; i < g_queueCount; ++i) {
    g_queue[i - 1] = g_queue[i];
  }
  g_queueCount--;
  return true;
}

static void handleBeaconFrame(const String& frame) {
  JsonDocument doc;
  if (deserializeJson(doc, frame) != DeserializationError::Ok) {
    Serial.println("[DROP] Invalid JSON");
    return;
  }

  const char* ambId = doc["amb_id"] | "";
  const double lat = doc["lat"] | 0.0;
  const double lon = doc["lon"] | 0.0;
  const float heading = doc["heading"] | 0.0f;
  const float speedKmh = doc["speed_kmh"] | 0.0f;
  const uint32_t ts = doc["ts"] | 0;
  const uint32_t nonce = doc["nonce"] | 0;
  const bool emergency = doc["emergency"] | false;
  const char* rxSig = doc["sig"] | "";

  // 1. Known ID (and its per-unit key) — reject before doing any crypto work.
  const int unitIdx = lookupUnitIndex(ambId);
  if (unitIdx < 0) {
    Serial.printf("[REJECT] Unknown ambulance ID: %s\n", ambId);
    return;
  }

  // 2. Emergency assertion is required to preempt a junction.
  if (!emergency) return;

  // 3. Replay guard (per unit, so interleaved ambulances don't reject each other).
  if (nonce <= g_lastNonce[unitIdx]) {
    Serial.printf("[REJECT] Replay nonce %lu <= %lu for %s\n",
                  static_cast<unsigned long>(nonce),
                  static_cast<unsigned long>(g_lastNonce[unitIdx]), ambId);
    return;
  }

  // 4. HMAC over the canonical string shared byte-for-byte with ambulance + backend.
  char canonical[160];
  snprintf(canonical, sizeof(canonical), "%s|%.6f|%.6f|%.1f|%.1f|%lu|%lu|%d",
           ambId, lat, lon, heading, speedKmh,
           static_cast<unsigned long>(ts), static_cast<unsigned long>(nonce),
           emergency ? 1 : 0);

  const String expected = computeHmacHex(String(canonical), AUTH_KEYS[unitIdx].secret).substring(0, 16);
  if (!expected.equalsIgnoreCase(rxSig)) {
    Serial.println("[REJECT] HMAC signature mismatch (possible spoof)");
    return;
  }
  g_lastNonce[unitIdx] = nonce;
  if (nonce - g_persistedNonce[unitIdx] >= 64) {
    char key[8];
    snprintf(key, sizeof(key), "u%d", unitIdx);
    g_prefs.putUInt(key, nonce);
    g_persistedNonce[unitIdx] = nonce;
  }

  // 5. Control-room policy: revoked / not active_dispatch are hard blocks.
  //    Fail closed if no policy has ever synced, unless demo escape hatch is on.
  if (g_policySynced) {
    if (g_manualOverride) {
      Serial.printf("[REJECT] Manual override active at %s — preemption blocked\n", JUNCTION_ID);
      return;
    }
    if (g_unitPolicy[unitIdx].revoked) {
      Serial.printf("[REJECT] %s revoked by control room\n", ambId);
      return;
    }
    if (!g_unitPolicy[unitIdx].activeDispatch) {
      Serial.printf("[REJECT] %s has no active dispatch ticket\n", ambId);
      return;
    }
  } else {
#if EDGE_ALLOW_UNSYNCED
    Serial.println("[WARN] EDGE_ALLOW_UNSYNCED=1: policy gate bypassed (offline demo only).");
#else
    Serial.println("[REJECT] No policy sync yet — failing closed (set EDGE_ALLOW_UNSYNCED=1 for offline demos).");
    return;
#endif
  }

  const double distM = haversineMeters(lat, lon, JUNCTION_LAT, JUNCTION_LON);

  // 6. Geofence.
  if (distM > GEOFENCE_M) {
    Serial.printf("[INFO] %s at %.1f m (> %.0f m geofence)\n", ambId, distM, GEOFENCE_M);
    return;
  }
  // 7. Speed > 5 km/h (stationary misuse).
  if (speedKmh < MIN_SPEED_KMH) {
    Serial.printf("[FLAG] %s stationary misuse blocked (%.1f km/h)\n", ambId, speedKmh);
    return;
  }
  // 8. Lane match within HEADING_TOL_DEG (30 deg).
  const int lane = headingToLane(heading);
  if (lane < 0) {
    Serial.printf("[FLAG] %s heading %.1f deg does not match any lane\n", ambId, heading);
    return;
  }
  // 9. Heading-away: once past the junction, don't flip it just because the
  //    ambulance is still inside the geofence (bearing is measured to the junction).
  const double bearingToJunc = bearingToJunctionDeg(lat, lon, JUNCTION_LAT, JUNCTION_LON);
  if (distM > HEADING_AWAY_MIN_DIST_M &&
      angularDiffDeg(heading, static_cast<float>(bearingToJunc)) > HEADING_AWAY_DEG) {
    Serial.printf("[INFO] %s moving away from junction (heading %.0f deg vs bearing %.0f deg)\n",
                  ambId, heading, bearingToJunc);
    return;
  }

  // A verified beacon from a different unit while a preemption is active joins
  // the edge FCFS queue (mirrors the backend) instead of being dropped.
  const bool preemptActive = (g_state == ST_PREEMPT_AMBER || g_state == ST_PREEMPT_ALL_RED ||
                              g_state == ST_PREEMPT_GREEN);
  if (preemptActive && g_preemptUnit >= 0 && unitIdx != g_preemptUnit) {
    queueTouch(unitIdx, lane);
    Serial.printf("[QUEUE] %s queued FCFS position %d (lane %d)\n", ambId, (int)g_queueCount, lane);
    return;
  }

  g_lastValidBeaconMs = millis();
  g_pendingLane = lane;
  g_preemptUnit = unitIdx;
  Serial.printf("[PREEMPT] %s verified | %.1f m | Lane %d\n", ambId, distM, lane);

  if (g_state == ST_NORMAL_GREEN && g_activeLane != lane) {
    transitionTo(ST_PREEMPT_AMBER);
  } else if (g_state == ST_NORMAL_GREEN && g_activeLane == lane) {
    transitionTo(ST_PREEMPT_GREEN);
  }
}

void setup() {
  Serial.begin(115200);
  for (int i = 0; i < 4; ++i) {
    pinMode(LED_RED[i], OUTPUT);
    pinMode(LED_AMBER[i], OUTPUT);
    pinMode(LED_GREEN[i], OUTPUT);
  }
  renderLights(g_activeLane, 'G');
  g_stateEnteredMs = millis();

  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_SS);
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);
  if (!LoRa.begin(LORA_FREQ_HZ)) {
    Serial.println("[ERR] LoRa init failed! Check 3.3V wiring.");
  } else {
    LoRa.setSyncWord(LORA_SYNC_WORD);
  }

  // Restore per-unit replay state from NVS so a reboot cannot reopen replay.
  g_prefs.begin("lifelane-sig", false);
  for (size_t i = 0; i < UNIT_COUNT; ++i) {
    char key[8];
    snprintf(key, sizeof(key), "u%d", (int)i);
    const uint32_t saved = g_prefs.getUInt(key, 0);
    g_lastNonce[i] = saved;
    g_persistedNonce[i] = saved;
  }

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  g_policyPollPending = true;  // first sync on the first loop() pass

  Serial.println("[BOOT] Signal controller ready (normal cycle active).");
}

void loop() {
  // Non-blocking policy cadence: HTTP is short (setTimeout 800 ms) and the
  // scheduler itself never delays the LoRa receive/state-machine work.
  if (g_policyPollPending || (millis() - g_lastPolicySyncMs) >= POLICY_SYNC_INTERVAL_MS) {
    g_policyPollPending = false;
    g_lastPolicySyncMs = millis();
    syncPolicy();
  }

  // Check incoming LoRa frames
  const int packetSize = LoRa.parsePacket();
  if (packetSize > 0) {
    String frame;
    while (LoRa.available()) frame += static_cast<char>(LoRa.read());
    handleBeaconFrame(frame);
  }

  const unsigned long elapsed = millis() - g_stateEnteredMs;

  switch (g_state) {
    case ST_NORMAL_GREEN:
      renderLights(g_activeLane, 'G');
      if (elapsed >= NORMAL_GREEN_MS) transitionTo(ST_NORMAL_AMBER);
      break;

    case ST_NORMAL_AMBER:
      renderLights(g_activeLane, 'Y');
      if (elapsed >= AMBER_MS) transitionTo(ST_NORMAL_ALL_RED);
      break;

    case ST_NORMAL_ALL_RED:
      renderLights(-1, 'R');
      if (elapsed >= ALL_RED_CLEAR_MS) {
        g_activeLane = (g_activeLane + 1) % 4;
        transitionTo(ST_NORMAL_GREEN);
      }
      break;

    case ST_PREEMPT_AMBER:
      renderLights(g_activeLane, 'Y');
      if (elapsed >= AMBER_MS) transitionTo(ST_PREEMPT_ALL_RED);
      break;

    case ST_PREEMPT_ALL_RED:
      renderLights(-1, 'R');
      if (elapsed >= ALL_RED_CLEAR_MS) {
        g_activeLane = g_pendingLane;
        transitionTo(ST_PREEMPT_GREEN);
      }
      break;

    case ST_PREEMPT_GREEN:
      renderLights(g_activeLane, 'G');
      const bool linkLost = (millis() - g_lastValidBeaconMs) > LINK_TIMEOUT_MS;
      const bool maxExpired = elapsed >= EMERGENCY_HOLD_MS;
      if (linkLost || maxExpired) {
        int nextUnit = -1;
        int nextLane = LANE_N;
        if (queuePollNext(&nextUnit, &nextLane)) {
          // Promote the next queued unit through amber clearance (never snap green).
          Serial.printf("[PROMOTE] Unit %s promoted from edge FCFS queue (lane %d).\n",
                        AUTH_KEYS[nextUnit].ambId, nextLane);
          g_preemptUnit = nextUnit;
          g_pendingLane = nextLane;
          g_lastValidBeaconMs = millis();  // grace period, mirrors backend fix
          transitionTo(ST_PREEMPT_AMBER);
        } else {
          Serial.println("[REVERT] Returning junction to normal cycle.");
          g_preemptUnit = -1;
          transitionTo(ST_NORMAL_AMBER);
        }
      }
      break;
  }
}
