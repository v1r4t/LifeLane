#pragma once

// Junction identity and coordinates (must match backend config)
#define JUNCTION_ID     "JUNC-01"
#define JUNCTION_LAT    11.01680
#define JUNCTION_LON    76.95580
#define GEOFENCE_M      100.0
#define HEADING_TOL_DEG 30.0
#define HEADING_AWAY_DEG 45.0
#define MIN_SPEED_KMH   5.0

// Control-room policy sync (GET /api/policy, no auth). The signal fails closed
// until one sync succeeds; set EDGE_ALLOW_UNSYNCED to 1 for offline demos only.
#define WIFI_SSID               "YOUR_WIFI_SSID"
#define WIFI_PASSWORD           "YOUR_WIFI_PASSWORD"
#define POLICY_URL              "http://192.168.1.100:8000/api/policy"
#define POLICY_SYNC_INTERVAL_MS 10000UL
#define EDGE_ALLOW_UNSYNCED     0

// Per-unit shared keys (must match backend engine.py DEFAULT_AMBULANCES secrets).
// Unknown amb_id values are rejected before any HMAC is attempted.
// Dev defaults; override at build time, e.g. -DAUTH_SECRET_AMB_108=\"...\".
#ifndef AUTH_SECRET_AMB_108
#define AUTH_SECRET_AMB_108 "ll-dev-secret-amb-108-change-in-prod"
#endif
#ifndef AUTH_SECRET_AMB_102
#define AUTH_SECRET_AMB_102 "ll-dev-secret-amb-102-change-in-prod"
#endif
#ifndef AUTH_SECRET_AMB_999
#define AUTH_SECRET_AMB_999 "ll-dev-secret-amb-999-change-in-prod"
#endif
struct AuthKey {
  const char* ambId;
  const char* secret;
};
static const AuthKey AUTH_KEYS[] = {
  { "AMB-108", AUTH_SECRET_AMB_108 },
  { "AMB-102", AUTH_SECRET_AMB_102 },
  { "AMB-999", AUTH_SECRET_AMB_999 },
};

// Safe phase durations (ms) — prevents sudden red-light snap collisions
#define NORMAL_GREEN_MS     10000UL
#define AMBER_MS             3000UL
#define ALL_RED_CLEAR_MS     2000UL
#define EMERGENCY_HOLD_MS   45000UL
#define LINK_TIMEOUT_MS      6000UL

// SX1278 LoRa 433 MHz pinout (VSPI)
#define LORA_SCK        18
#define LORA_MISO       19
#define LORA_MOSI       23
#define LORA_SS         5
#define LORA_RST        14
#define LORA_DIO0       26
#define LORA_FREQ_HZ    433E6
#define LORA_SYNC_WORD  0xA5

// 4-way LED pins: North(0), East(1), South(2), West(3)
static const int LED_RED[4]    = { 13, 25,  4, 21 };
static const int LED_AMBER[4]  = { 12, 33, 16, 22 };
static const int LED_GREEN[4]  = { 27, 32, 17, 15 };
