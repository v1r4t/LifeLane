/**
 * LifeLane — Ambulance On-Board Unit (ESP32 + NEO-M8N GPS + SX1278 LoRa)
 *
 * Broadcasts HMAC-SHA256 signed emergency beacons every 1 s over 433 MHz LoRa
 * (offline fast path to traffic signals) and optionally mirrors telemetry over
 * Wi-Fi HTTP to the FastAPI monitoring backend (audit + anti-misuse path).
 *
 * Includes SIM_GPS demo mode so indoor presentations run reliably without a GPS lock.
 */
#include <Arduino.h>
#include <SPI.h>
#include <Wire.h>
#include <LoRa.h>
#include <TinyGPSPlus.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include "mbedtls/md.h"
#include "config.h"

static TinyGPSPlus gps;
static HardwareSerial gpsSerial(2);
static Adafruit_SSD1306 display(128, 64, &Wire, -1);

// Nonce counter is persisted to NVS: the backend keeps the highest accepted
// nonce across restarts, so restarting at 1 after a reboot would brick this
// unit (every beacon would look like a replay). Boot resumes 10000 above the
// last persisted floor, and the floor is re-persisted every 500 beacons.
static uint32_t g_nonce = 1;
static uint32_t g_sincePersist = 0;
static Preferences g_prefs;
static unsigned long g_lastBeaconMs = 0;
static bool g_emergencyActive = false;
static bool g_lastBtnState = HIGH;
static bool g_oledOk = false;

// Simulated northbound approach toward junction JUNC-01 (11.0168, 76.9558)
struct Waypoint { double lat; double lon; float heading; float speedKmh; };
static const Waypoint kSimRoute[] = {
  { 11.01500, 76.95580, 0.0f, 38.0f },  // ~200 m south
  { 11.01545, 76.95580, 0.0f, 36.0f },  // ~150 m south
  { 11.01595, 76.95580, 0.0f, 34.0f },  // ~95 m south  -> INSIDE 100m geofence
  { 11.01630, 76.95580, 0.0f, 30.0f },  // ~55 m south
  { 11.01662, 76.95580, 0.0f, 26.0f },  // ~20 m south
  { 11.01685, 76.95580, 0.0f, 28.0f },  // Passing junction
  { 11.01730, 76.95580, 0.0f, 35.0f },  // ~55 m north (exiting)
  { 11.01795, 76.95580, 0.0f, 40.0f },  // ~128 m north -> clears junction
};
static size_t g_simIdx = 0;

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
  for (int i = 0; i < 32; ++i) {
    sprintf(hex + (i * 2), "%02x", hmacOut[i]);
  }
  hex[64] = '\0';
  return String(hex);
}

static void updateOled(const char* mode, double lat, double lon, float spd, const char* txStatus) {
  if (!g_oledOk) return;
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);
  display.printf("LifeLane %s", DEVICE_ID);
  display.setCursor(0, 14);
  display.printf("EMRG: %s (%s)", g_emergencyActive ? "ON" : "OFF", mode);
  display.setCursor(0, 28);
  display.printf("%.5f, %.5f", lat, lon);
  display.setCursor(0, 40);
  display.printf("SPD: %.1f km/h #%lu", spd, static_cast<unsigned long>(g_nonce));
  display.setCursor(0, 54);
  display.print(txStatus);
  display.display();
}

static void transmitBeacon(double lat, double lon, float heading, float speedKmh) {
  // ts is an uptime-based sequence correlate (seconds since boot), NOT wall-clock
  // time. The backend intentionally does not epoch-check it; it is covered by HMAC.
  const uint32_t ts = static_cast<uint32_t>(millis() / 1000UL);
  const uint32_t nonce = g_nonce++;
  if (++g_sincePersist >= 500) {
    g_sincePersist = 0;
    g_prefs.putUInt("nonce", g_nonce);  // next value to use; boot adds headroom
  }

  // Canonical signing string must match firmware/signal and backend/engine.py
  char canonical[160];
  snprintf(canonical, sizeof(canonical), "%s|%.6f|%.6f|%.1f|%.1f|%lu|%lu|%d",
           DEVICE_ID, lat, lon, heading, speedKmh,
           static_cast<unsigned long>(ts), static_cast<unsigned long>(nonce),
           g_emergencyActive ? 1 : 0);

  const String sig = computeHmacHex(String(canonical), DEVICE_SECRET).substring(0, 16);

  JsonDocument doc;
  doc["amb_id"] = DEVICE_ID;
  doc["lat"] = lat;
  doc["lon"] = lon;
  doc["heading"] = heading;
  doc["speed_kmh"] = speedKmh;
  doc["ts"] = ts;
  doc["nonce"] = nonce;
  doc["emergency"] = g_emergencyActive;
  doc["sig"] = sig;

  String frame;
  serializeJson(doc, frame);

  // Path A: Low-latency offline LoRa broadcast (<200 ms)
  LoRa.beginPacket();
  LoRa.print(frame);
  LoRa.endPacket();

  // Path B: Optional Wi-Fi telemetry push for monitoring & anti-misuse audit
  if (WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    http.setTimeout(400);
    http.begin(BACKEND_URL);
    http.addHeader("Content-Type", "application/json");
    http.POST(frame);
    http.end();
  }

  Serial.println("[TX] " + frame);
}

void setup() {
  Serial.begin(115200);

  g_prefs.begin("lifelane-amb", false);
  const uint32_t savedNonce = g_prefs.getUInt("nonce", 0);
  g_nonce = savedNonce + 10000UL;  // headroom: never reuse a previously sent nonce
  Serial.printf("[BOOT] Nonce floor loaded (saved=%lu, starting at %lu)\n",
                static_cast<unsigned long>(savedNonce),
                static_cast<unsigned long>(g_nonce));
  pinMode(BTN_EMERGENCY, INPUT_PULLUP);
  pinMode(BTN_SIM_MODE, INPUT_PULLUP);
  pinMode(STATUS_LED_PIN, OUTPUT);
  digitalWrite(STATUS_LED_PIN, LOW);

  gpsSerial.begin(GPS_BAUD, SERIAL_8N1, GPS_RX_PIN, GPS_TX_PIN);

  g_oledOk = display.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  if (g_oledOk) {
    display.clearDisplay();
    display.setTextSize(1);
    display.setTextColor(SSD1306_WHITE);
    display.setCursor(0, 20);
    display.println("LifeLane Boot");
    display.display();
  }

  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_SS);
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);
  if (!LoRa.begin(LORA_FREQ_HZ)) {
    Serial.println("[ERR] LoRa init failed! Check 3.3V wiring.");
  } else {
    LoRa.setSyncWord(LORA_SYNC_WORD);
  }

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.println("[BOOT] Ambulance unit ready.");
}

void loop() {
  while (gpsSerial.available() > 0) {
    gps.encode(gpsSerial.read());
  }

  // Toggle emergency priority button (simple debounce)
  const bool btnState = digitalRead(BTN_EMERGENCY);
  if (g_lastBtnState == HIGH && btnState == LOW) {
    g_emergencyActive = !g_emergencyActive;
    digitalWrite(STATUS_LED_PIN, g_emergencyActive ? HIGH : LOW);
    Serial.printf("[BTN] Emergency priority: %s\n", g_emergencyActive ? "ON" : "OFF");
    delay(150);
  }
  g_lastBtnState = btnState;

  if (millis() - g_lastBeaconMs < BEACON_INTERVAL_MS) return;
  g_lastBeaconMs = millis();

  const bool useSim = (digitalRead(BTN_SIM_MODE) == LOW) ||
                      (!gps.location.isValid() && SIM_GPS_DEFAULT == 1);

  double lat = 0.0, lon = 0.0;
  float heading = 0.0f, speedKmh = 0.0f;
  const char* modeLabel = "GPS";

  if (useSim) {
    const Waypoint& wp = kSimRoute[g_simIdx];
    lat = wp.lat; lon = wp.lon; heading = wp.heading; speedKmh = wp.speedKmh;
    g_simIdx = (g_simIdx + 1) % (sizeof(kSimRoute) / sizeof(kSimRoute[0]));
    modeLabel = "SIM";
  } else if (gps.location.isValid()) {
    lat = gps.location.lat();
    lon = gps.location.lng();
    heading = gps.course.isValid() ? static_cast<float>(gps.course.deg()) : 0.0f;
    speedKmh = gps.speed.isValid() ? static_cast<float>(gps.speed.kmph()) : 0.0f;
  } else {
    updateOled("NO-FIX", 0, 0, 0, "Waiting GPS fix...");
    return;
  }

  if (g_emergencyActive) {
    transmitBeacon(lat, lon, heading, speedKmh);
    updateOled(modeLabel, lat, lon, speedKmh, "LoRa TX: SIGNED");
  } else {
    updateOled(modeLabel, lat, lon, speedKmh, "Standby (press BTN)");
  }
}
