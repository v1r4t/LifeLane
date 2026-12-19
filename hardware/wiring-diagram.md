# Wiring Diagrams & Pinouts — LifeLane

Both units use **ESP32-WROOM-32** at **3.3 V logic** (do **not** feed 5 V into SX1278 LoRa VCC or ESP32 GPIOs).

---

## 1. Ambulance Unit (On-Board Transmitter)

| Peripheral | Peripheral Pin | ESP32 Pin | Notes |
| :--- | :--- | :--- | :--- |
| **SX1278 LoRa (Ra-02)** | VCC | `3V3` | Strictly 3.3 V |
| SX1278 LoRa (Ra-02) | GND | `GND` | Common ground |
| SX1278 LoRa (Ra-02) | SCK | `GPIO 18` | VSPI Clock |
| SX1278 LoRa (Ra-02) | MISO | `GPIO 19` | VSPI MISO |
| SX1278 LoRa (Ra-02) | MOSI | `GPIO 23` | VSPI MOSI |
| SX1278 LoRa (Ra-02) | NSS (CS) | `GPIO 5` | Chip Select |
| SX1278 LoRa (Ra-02) | RST | `GPIO 14` | Hardware Reset |
| SX1278 LoRa (Ra-02) | DIO0 (IRQ) | `GPIO 26` | Packet Ready IRQ |
| **NEO-M8N / NEO-6M GPS** | VCC / GND | `3V3` / `GND` | Or 5V if breakout has onboard 3.3V reg |
| GPS Module | TX | `GPIO 16` (RX2) | UART2 RX (9600 baud) |
| GPS Module | RX | `GPIO 17` (TX2) | UART2 TX |
| **0.96" OLED (SSD1306)** | VCC / GND | `3V3` / `GND` | I2C address `0x3C` |
| OLED | SDA / SCL | `GPIO 21` / `GPIO 22` | Default I2C bus |
| **Emergency Button** | Pin 1 / Pin 2 | `GPIO 32` / `GND` | `INPUT_PULLUP` (press = LOW) |
| **SIM_GPS Demo Toggle** | Pin 1 / Pin 2 | `GPIO 33` / `GND` | Optional indoor demo switch |
| **Status LED / Buzzer** | Anode (+220 Ω) | `GPIO 25` | Active feedback |

---

## 2. Traffic Signal Unit (Roadside Controller — 4-Way Intersection)

| Peripheral | Peripheral Pin | ESP32 Pin | Notes |
| :--- | :--- | :--- | :--- |
| **SX1278 LoRa (Ra-02)** | VCC / GND | `3V3` / `GND` | Strictly 3.3 V |
| SX1278 LoRa (Ra-02) | SCK / MISO / MOSI | `18 / 19 / 23` | VSPI |
| SX1278 LoRa (Ra-02) | NSS / RST / DIO0 | `5 / 14 / 26` | Same radio pinout |
| **North Approach (N)** | Red / Amber / Green | `GPIO 13 / 12 / 27` | Each via 220 Ω resistor to GND |
| **East Approach (E)** | Red / Amber / Green | `GPIO 25 / 33 / 32` | Each via 220 Ω resistor to GND |
| **South Approach (S)** | Red / Amber / Green | `GPIO 4 / 16 / 17` | Each via 220 Ω resistor to GND |
| **West Approach (W)** | Red / Amber / Green | `GPIO 21 / 22 / 15` | Each via 220 Ω resistor to GND |

> **Boot-Strap Pin Check:** `GPIO 12` (North Amber) must not be pulled HIGH at boot; standard LED-to-GND sinks LOW so boot succeeds safely. If adding opto-isolated relays (active-LOW), move North Amber off `GPIO 12`.

---

## 3. Block Diagram

```text
+-----------------------------------+            433 MHz LoRa (<200 ms)           +------------------------------------+
|       AMBULANCE UNIT (5 V)        |  ---------------------------------------->  |       SIGNAL UNIT (5 V PoC)        |
|  ESP32 + NEO-M8N GPS + SX1278     |    HMAC-SHA256 signed JSON/binary frame     |  ESP32 + SX1278 + 4-Way LED Rig    |
|  Button + OLED + SIM_GPS toggle   |                                             |  Amber->All-Red->Green + Watchdog  |
+-----------------+-----------------+                                             +-----------------+------------------+
                  | Wi-Fi (PoC) / 4G LTE (Prod)                                                     | Wi-Fi / Ethernet
                  v                                                                                 v
            +-----------------------------------------------------------------------------------------------+
            |                     FastAPI Backend + Anti-Misuse Engine + SQLite Audit Log                   |
            |   Active Dispatch Gate | HMAC + Nonce Replay Guard | Stationary/Rate Anomaly Detection        |
            +-----------------------------------------------+-----------------------------------------------+
                                                            | WebSockets (Real-time)
                                                            v
                                            +-------------------------------+
                                            | Dedicated Team Dashboard      |
                                            | React + Leaflet OSM + Alerts  |
                                            | 1-Click Revoke / Override     |
                                            +-------------------------------+
```

See [circuit_diagram.png](circuit_diagram.png) for the visual wiring schematic.
