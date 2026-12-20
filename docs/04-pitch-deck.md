# Card 04: Pitch Deck Outline — LifeLane (10 Slides)

> Generated file: `submissions/04_Pitch_Deck.pptx` (widescreen 16:9, well under 50 MB, **starts with Novelty** as required by Card 04).

1. **Title + Novelty First** — *LifeLane: Audited Ambulance Preemption* — Why a blind 100 m RF button fails, and how our 4-layer novelty (directional geofence, offline LoRa fast path, safe Amber/All-Red clearance, cryptographic anti-misuse + kill-switch) changes the game.
2. **The Problem & Evidence** — MoRTH 2022–2023 data: 4,80,583 accidents, 1,72,890 fatalities (2023), 66.5% ages 18–45, Golden Hour bottleneck.
3. **The Solution: Dual-Path Hybrid** — Embeds `docs/assets/architecture_diagram.png` + who uses it (108/EMS drivers, traffic signal edge controllers, dedicated ICCC monitoring team).
4. **How Anti-Misuse Works** — 5 security/safety gates: HMAC-SHA256, nonce replay guard, active-dispatch check, speed > 5 km/h & heading check, 1-click revoke & CSV audit.
5. **Current Stage: Working PoC** — Full hardware firmware (ESP32 + LoRa + GPS), FastAPI backend, React + Leaflet dashboard, simulator, and automated tests. Embeds `hardware/circuit_diagram.png`.
6. **Road Safety Impact & Measured Results** — Embeds `docs/assets/benchmark_chart.png` — −38 s est. wait/junction, all test scenarios passed, zero conflicting green phases.
7. **Feasibility & Adoption** — Who deploys it (Traffic Police / Smart City ICCC / 108 EMS), BoM cost breakdown (₹2,830 PoC; ~₹3,100 ambulance / ~₹2,400 junction retrofit), opto-isolated dry-contact cabinet safety.
8. **Scalability** — From 1 junction → hospital corridor → district → state (PostGIS, MQTT cluster, 4G LTE A7670C, ATECC608A hardware key vault, ~₹35/junction/month shared cloud).
9. **Team** — Two placeholder cards: `[Member 1]` Embedded, Firmware & Backend Lead (ESP32 ambulance + signal firmware, LoRa 433 MHz link, HMAC/replay engine, FastAPI + SQLite + WebSocket backend, security gates); `[Member 2]` Frontend, Simulation & Docs Lead (React + Leaflet control room, scenario controls, CSV audit export, benchmark simulator, pytest suite, BoM/cost model, Card 01/03/04 write-ups and demo script). Replace names before final export.
10. **Roadmap & Support Needed** — Phase 1 (closed-campus hardware trial), Phase 2 (5-junction municipal corridor pilot with ICCC), Phase 3 (district-wide AIS-125 ambulance fleet integration).
