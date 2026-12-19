/**
 * LifeLane — Traffic Signal Roadside Controller (ESP32 + SX1278 LoRa + 4-Way Rig)
 *
 * Security & Safety Rules enforced at the edge:
 *   1. HMAC-SHA256 signature verification (rejects spoofed RF beacons)
 *   2. Monotonic nonce replay protection (rejects captured/replayed packets)
 *   3. Haversine 100 m geofence + heading-vector match (+/- 45 deg) + speed > 5 km/h
 *   4. Fail-safe state machine: Amber (3s) -> All-Red (2s) -> Emergency Green
 *   5. Watchdog auto-revert if beacon stops arriving or max hold (45s) expires
 */
#include <Arduino.h>
#include <SPI.h>
#include <LoRa.h>
#include <ArduinoJson.h>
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

static PhaseState g_state = ST_NORMAL_GREEN;
static int g_activeLane = LANE_N;
static int g_pendingLane = LANE_N;
static unsigned long g_stateEnteredMs = 0;
static unsigned long g_lastValidBeaconMs = 0;
static uint32_t g_lastNonce = 0;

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

// Heading -> approach direction (e.g., heading 0 deg = driving North = arriving on South approach)
static int headingToLane(float headingDeg) {
  if (angularDiffDeg(headingDeg, 0.0f)   <= HEADING_TOL_DEG) return LANE_S;
  if (angularDiffDeg(headingDeg, 90.0f)  <= HEADING_TOL_DEG) return LANE_W;
  if (angularDiffDeg(headingDeg, 180.0f) <= HEADING_TOL_DEG) return LANE_N;
  if (angularDiffDeg(headingDeg, 270.0f) <= HEADING_TOL_DEG) return LANE_E;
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

  if (strcmp(ambId, AUTH_AMB_ID) != 0) {
    Serial.printf("[REJECT] Unauthorized ID: %s\n", ambId);
    return;
  }
  if (!emergency) return;

  // Replay guard
  if (nonce <= g_lastNonce) {
    Serial.printf("[REJECT] Replay nonce %lu <= %lu\n",
                  static_cast<unsigned long>(nonce), static_cast<unsigned long>(g_lastNonce));
    return;
  }

  char canonical[160];
  snprintf(canonical, sizeof(canonical), "%s|%.6f|%.6f|%.1f|%.1f|%lu|%lu|%d",
           ambId, lat, lon, heading, speedKmh,
           static_cast<unsigned long>(ts), static_cast<unsigned long>(nonce),
           emergency ? 1 : 0);

  const String expected = computeHmacHex(String(canonical), AUTH_SECRET).substring(0, 16);
  if (!expected.equalsIgnoreCase(rxSig)) {
    Serial.println("[REJECT] HMAC signature mismatch (possible spoof)");
    return;
  }
  g_lastNonce = nonce;

  const double distM = haversineMeters(lat, lon, JUNCTION_LAT, JUNCTION_LON);
  const int lane = headingToLane(heading);

  if (distM > GEOFENCE_M) {
    Serial.printf("[INFO] %s at %.1f m (> %.0f m geofence)\n", ambId, distM, GEOFENCE_M);
    return;
  }
  if (speedKmh < MIN_SPEED_KMH) {
    Serial.printf("[FLAG] %s stationary misuse blocked (%.1f km/h)\n", ambId, speedKmh);
    return;
  }
  if (lane < 0) {
    Serial.printf("[FLAG] %s heading %.1f deg does not match any lane\n", ambId, heading);
    return;
  }

  g_lastValidBeaconMs = millis();
  g_pendingLane = lane;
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
  Serial.println("[BOOT] Signal controller ready (normal cycle active).");
}

void loop() {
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
        Serial.println("[REVERT] Returning junction to normal cycle.");
        transitionTo(ST_NORMAL_AMBER);
      }
      break;
  }
}
