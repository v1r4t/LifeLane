#pragma once

// Junction identity and coordinates (must match backend config)
#define JUNCTION_ID     "JUNC-01"
#define JUNCTION_LAT    11.01680
#define JUNCTION_LON    76.95580
#define GEOFENCE_M      100.0
#define HEADING_TOL_DEG 45.0
#define MIN_SPEED_KMH   5.0

// Authorized device secret (in production, fetch rotating keys from backend)
#define AUTH_AMB_ID     "AMB-108"
#define AUTH_SECRET     "ll-dev-secret-amb-108-change-in-prod"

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
