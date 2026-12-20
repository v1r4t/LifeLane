#pragma once

// Replace with your local Wi-Fi credentials and FastAPI server IP before flashing.
#define WIFI_SSID       "YOUR_WIFI_SSID"
#define WIFI_PASSWORD   "YOUR_WIFI_PASSWORD"
#define BACKEND_URL     "http://192.168.1.100:8000/api/beacon"

// Per-ambulance shared secret (provisioned in production inside ATECC608A secure element).
// Must match the AMB-108 entry in the signal unit AUTH_KEYS table and backend
// engine.py DEFAULT_AMBULANCES. Other fleet units have their own keys there.
#define DEVICE_ID       "AMB-108"
// Dev default; override at build time with -DDEVICE_SECRET=\"...\" (see platformio.ini).
#ifndef DEVICE_SECRET
#define DEVICE_SECRET   "ll-dev-secret-amb-108-change-in-prod"
#endif

// Default when the PlatformIO build flag is absent (indoor demo route).
#ifndef SIM_GPS_DEFAULT
#define SIM_GPS_DEFAULT 1
#endif

// SX1278 LoRa 433 MHz pinout (VSPI)
#define LORA_SCK        18
#define LORA_MISO       19
#define LORA_MOSI       23
#define LORA_SS         5
#define LORA_RST        14
#define LORA_DIO0       26
#define LORA_FREQ_HZ    433E6
#define LORA_SYNC_WORD  0xA5

// GPS UART2
#define GPS_RX_PIN      16
#define GPS_TX_PIN      17
#define GPS_BAUD        9600

// UI pins
#define BTN_EMERGENCY   32   // Active LOW (INPUT_PULLUP)
#define BTN_SIM_MODE    33   // Hold LOW to replay indoor demo route
#define STATUS_LED_PIN  25

// Beacon cadence
#define BEACON_INTERVAL_MS 1000
