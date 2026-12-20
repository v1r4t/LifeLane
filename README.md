# LifeLane — Audited Ambulance Traffic Signal Preemption

> **Hackathon Proof of Concept (Card 02)** — Hardware + Software hybrid repository built strictly to the [Online Hackathon Submission Guidelines](docs/01-idea-submission.md).

![LifeLane Architecture](docs/assets/architecture_diagram.png)

---

## 1. Theme and Problem
- **Theme:** Emergency Care that Saves Crash Victims
- **Problem:** In India, **4,80,583** road accidents and **1,72,890** fatalities occurred in 2023 (MoRTH; **4,61,312** crashes and **1,68,491** deaths in 2022, with **66.5%** of victims aged 18–45). Nearly half of avoidable trauma deaths hinge on reaching hospital care within the 60-minute **Golden Hour**, yet ambulances lose 30–90 s at every red-light junction. Naive RF preemption buttons fail because anyone can spoof or trigger them while stationary, and snapping cross-traffic straight from Green to Red risks intersection collisions.

## 2. Solution Overview
**LifeLane** connects an ambulance on-board unit, a roadside traffic-signal controller, and a dedicated control-room monitoring dashboard:
- **Ambulance Drivers / 108 EMS:** Broadcast HMAC-SHA256 signed emergency beacons over 433 MHz LoRa.
- **Traffic Signal Edge Controller:** Within a **100 m geofence**, verifies identity, signed heading (approach lane), speed (> 5 km/h) and the latest control-room policy (dispatch / revocation / manual override), then runs a **safe Amber → All-Red → Emergency Green** sequence. It fails closed until its first policy sync; `EDGE_ALLOW_UNSYNCED=1` is an explicit offline-demo bypass.
- **Dedicated Monitoring Team (ICCC / Traffic Police):** Watches live map geofences, verifies active dispatch tickets, receives instant misuse alerts, exports CSV audit logs, and can **revoke a token or force normal cycle in one click** — enforced at the edge as well as in the backend whenever the signal has connectivity.

## 3. How It Works
- **Dual-Path Hybrid Communication:**
  1. **Offline Fast Path (Safety-Critical):** `ESP32 + NEO-M8N GPS + SX1278 LoRa (433 MHz)` talks directly to the signal ESP32 in **< 200 ms**, even during cellular outages.
  2. **Audit & Oversight Path:** Both units push telemetry over Wi-Fi/4G to the **FastAPI + SQLite + WebSocket** backend and **React + Leaflet OpenStreetMap** dashboard.
- **Security & Anti-Misuse Gates:**
  1. **HMAC-SHA256** signature (per-ambulance secret; ATECC608A in production).
  2. **Monotonic nonce** replay rejection.
  3. **Active-dispatch / revocation gate** (must be marked `ACTIVE_DISPATCH` by the control room; a revoked token is blocked by both backend and edge firmware).
  4. **Directional geofence + speed gate:** 100 m Haversine radius, heading aligned toward junction (±30° lane match, 45° heading-away rejection), speed > 5 km/h (blocks parked misuse & vehicles moving away).
  5. **Multi-ambulance FCFS queue** with promotion through amber clearance + **45 s watchdog auto-revert**; **Force Normal** holds the junction until an operator resumes it; at most **8 new preemption triggers per unit per minute** (rate limit).
  6. **Hash-chained audit log:** every event is linked to the previous row's hash; `GET /api/audit/verify` detects edits or deletions, and the CSV export includes both hashes.
- **Hardware Wiring:** See [hardware/wiring-diagram.md](hardware/wiring-diagram.md), [hardware/circuit_diagram.png](hardware/circuit_diagram.png), and [hardware/wokwi-signal-diagram.json](hardware/wokwi-signal-diagram.json).

![Hardware Circuit Diagram](hardware/circuit_diagram.png)

## 4. Setup and Run

### Option A — Software PoC & Interactive Dashboard (Zero Hardware Needed)
```powershell
# 1. Start FastAPI backend + WebSockets (port 8000)
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload --port 8000

# 2. In a second terminal, start React + Leaflet Control Room (port 5173)
cd dashboard
npm install
npm run dev
```
Open `http://localhost:5173` and click any **Interactive Test Scenario** button (*Normal Emergency*, *Spoof*, *Replay*, *Stationary Misuse*, *No Active Dispatch*, *Multi-Ambulance*, *Heading Away*). Operator controls (scenarios, dispatch toggles, revoke, force/resume normal) require an admin token: the first click reveals a header input — enter the demo admin token (default `lifelane-demo-token`; set `LIFELANE_ADMIN_TOKEN` on the backend to change it). The token stays in browser memory only. Set `LIFELANE_CORS_ORIGINS` (comma-separated) if the dashboard is served from another origin.

Per-unit signing secrets can be overridden without editing code via `LIFELANE_SECRET_AMB_108`, `LIFELANE_SECRET_AMB_102`, etc. (dev defaults are used when unset). Backend read-only endpoints: `GET /api/health`, `/api/state`, `/api/policy`, `/api/audit`, `/api/audit/verify`, `/api/audit/export.csv`. Mutating endpoints require header `X-Admin-Token`: `PATCH /api/ambulances/{id}`, `POST /api/junctions/{id}/force-normal`, `POST /api/junctions/{id}/resume`, `POST /api/simulate`. `GET /api/policy` returns the live dispatch/revocation/manual-override state polled by the signal ESP32.

> **Tip:** To run `uvicorn` from inside `backend/` instead: `cd backend; uvicorn main:app --reload --port 8000`.

### Option B — Run Benchmark Simulator & Automated Tests
```powershell
python simulator/simulate.py
python -m pytest tests -v
```

### Option C — Flash ESP32 Hardware Firmware (PlatformIO)
1. Install [PlatformIO](https://platformio.org/) (VS Code extension or CLI).
2. Wire both units per [hardware/wiring-diagram.md](hardware/wiring-diagram.md) (**3.3 V ONLY for SX1278 LoRa**).
3. Update `WIFI_SSID`, `WIFI_PASSWORD`, and `BACKEND_URL` in `firmware/ambulance/src/config.h`. For the signal unit, also set `WIFI_SSID`, `WIFI_PASSWORD`, and `POLICY_URL` in `firmware/signal/src/config.h` so it can poll `/api/policy`. Without a successful sync it fails closed; set `EDGE_ALLOW_UNSYNCED=1` there only for offline demos.
4. Flash:
   ```powershell
   pio run -d firmware/ambulance -t upload
   pio run -d firmware/signal -t upload
   ```
5. For indoor demos without GPS fix, `SIM_GPS_DEFAULT=1` automatically replays a realistic northbound approach track.

## 5. Data or Components (with Cost)
- **Full Bill of Materials:** [hardware/bom.csv](hardware/bom.csv) and [hardware/bom.md](hardware/bom.md)
- **Core PoC Total (safe 5 V low-voltage build):** **₹2,830 (~$34.00)**
  - Ambulance Unit (`ESP32` + `NEO-M8N GPS` + `SX1278 LoRa` + `OLED` + button/power): **₹1,800 (~$21.60)**
  - Traffic Signal Unit (`ESP32` + `SX1278 LoRa` + 12 R/Y/G LEDs + breadboard/power): **₹1,030 (~$12.40)**
- **Production Retrofit Estimate:** ~₹3,100/ambulance (with 4G LTE + ATECC608A), ~₹2,400/junction (with opto-isolated dry-contact relay cabinet interface), ~₹35/junction/month shared cloud.
- **Map & Evidence Data:** Standard OpenStreetMap tiles (no API key needed); road safety stats from MoRTH *Road Accidents in India* 2022 & 2023.

## 6. Results

### Measured Software Verification & Benchmark
Run via `python simulator/simulate.py` ([simulator/benchmark_results.json](simulator/benchmark_results.json)):

![Benchmark Results](docs/assets/benchmark_chart.png)

| Metric | Measured Result | Conditions |
| :--- | :--- | :--- |
| Scenario suite pass rate | **12 / 12 (100%)** | Geofence, spoof, replay, stationary, no-dispatch, revoked, moving-away, multi-ambulance FCFS queue promotion, manual-override hold/release |
| Avg engine processing latency | **0.0292 ms / beacon** | Averaged over 1,000 HMAC-signed beacons (`34204.9 beacons/sec`) |
| Safe phase sequence verified | **Amber → All-Red → Green** | Zero simultaneous conflicting greens across N/E/S/W |
| Est. wait reduction per junction | **~38 s (43 s → 5 s)** | Modeled vs 90 s 4-way cycle; 3 s amber + 2 s all-red on real road |

### Where It Fails (Known Limitations & Mitigations)
1. **Urban-canyon GPS drift (±5–15 m):** Tall buildings can jitter coordinates near the 100 m boundary. *Mitigation:* Use NEO-M8N (multi-constellation), add heading-vector check, and fuse LoRa RSSI sanity thresholds.
2. **Physical queue spillover:** Turning the signal Green clears the intersection light, but bumper-to-bumper vehicles stopped ahead still need room to move. *Mitigation:* Trigger an advance 100–200 m warning chime/strobe or pair with Smart City VMS signs.
3. **Simultaneous ambulances on perpendicular lanes:** First-come, first-served queuing protects cross-traffic safety but delays the second ambulance by one clearance cycle. *Mitigation:* Add priority tiers (critical trauma/ALS) and dynamic clearance duration in Phase 2.
4. **Key extraction on bare ESP32:** Dev boards store secrets in flash. *Mitigation:* Move keys to an **ATECC608A hardware secure element** in field deployments.
5. **Indoor GPS lock:** GPS modules cannot lock indoors during demos. *Mitigation:* Built-in `SIM_GPS` toggle switch for benchtop testing.
6. **Offline edge revocation lag:** If the signal ESP32 cannot reach the backend, runtime revoke/dispatch changes cannot reach it; it fails closed by default rather than accepting stale policy. *Mitigation:* `EDGE_ALLOW_UNSYNCED=1` for offline demos, and restore connectivity for live operation.

## 7. Demo and Pitch Links
- **Idea Submission (Card 01):** [submissions/01_Idea_Submission.docx](submissions/01_Idea_Submission.docx) | [docs/01-idea-submission.md](docs/01-idea-submission.md)
- **Demo Video (Card 03, ≤ 2 min):** `[PASTE GOOGLE DRIVE VIDEO LINK HERE — Anyone with link can view]` *(Script: [docs/03-demo-video-script.md](docs/03-demo-video-script.md))*
- **Pitch Deck (Card 04, ≤ 10 slides, PDF/PPT ≤ 50 MB):** `[PASTE GOOGLE DRIVE PITCH DECK LINK HERE]` *(File: [submissions/04_Pitch_Deck.pptx](submissions/04_Pitch_Deck.pptx))*
- **Physical Build Photos:** See checklist in [hardware/photos/README.md](hardware/photos/README.md)

## 8. Team
| Member | Role | What They Built |
| :--- | :--- | :--- |
| Sai Manideep Reddy  | Embedded, Firmware & Backend Lead | ESP32 ambulance + signal firmware, LoRa 433 MHz link, HMAC/replay engine, FastAPI + SQLite + WebSocket backend, security gates |
| Dhruva Vura | Frontend, Simulation & Docs Lead | React + Leaflet control room, scenario controls, CSV audit export, benchmark simulator, pytest suite, BoM/cost model, Card 01/03/04 write-ups and demo script |

---

## Repository Layout
```text
├── README.md                          # This 8-section Card 02 README
├── backend/                           # FastAPI + WebSockets + Anti-Misuse Engine + SQLite
├── dashboard/                         # React + Vite + Tailwind + Leaflet OSM Control Room
├── firmware/
│   ├── ambulance/                     # PlatformIO ESP32 + GPS + LoRa + HMAC + SIM_GPS
│   └── signal/                        # PlatformIO ESP32 + LoRa + Safe Phase State Machine
├── hardware/                          # bom.csv, bom.md, wiring-diagram.md, circuit_diagram.png, Wokwi JSON
├── simulator/                         # simulate.py + benchmark_results.json
├── tests/                             # pytest unit & FastAPI integration tests
├── docs/                              # Card 01, 03, 04 markdown docs + generated assets
└── submissions/                       # Ready-to-upload .docx, .pptx, .zip, SUBMISSION_CHECKLIST.md
```
