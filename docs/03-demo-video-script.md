# Card 03: Demo Video Script & Filming Guide (≤ 2 Minutes)

> **Guideline requirement:** Show the working product (NOT slides), **2 minutes maximum**, uploaded to Google Drive with view access enabled for evaluators.

---

## Timestamped Script (Total: 1:55 — 5 s safety buffer)

| Segment | Time | Visual (What to Film) | Voiceover (Exact Lines) |
| :--- | :--- | :--- | :--- |
| **1. Problem** | `0:00 – 0:20` (20 s) | Quick clip of city traffic / red-light ambulance jam (or top-down toy road rig with red lights blocking an ambulance). Overlay text: *"1,72,890 road deaths/yr (MoRTH 2023) • Golden Hour = 60 min"*. | "In India, over 1.72 lakh lives are lost on roads every year. Every red light steals 30 to 90 seconds from an ambulance racing inside the Golden Hour. Simple RF remotes get misused and cause sudden red-light crashes." |
| **2. Hardware + Core Preemption** | `0:20 – 0:55` (35 s) | Split screen or side-by-side: **Ambulance ESP32 unit** (press Emergency button, OLED shows `LoRa TX: SIGNED`) + **4-way LED rig** + **Live Dashboard Map**. Trigger **Normal Emergency** scenario. Zoom in as lane goes **Amber → All-Red → Green** and circle lights emerald on Leaflet map. | "Meet LifeLane. Our ambulance unit broadcasts an HMAC-signed 433 MHz LoRa beacon — works even without internet. Inside the 100-meter geofence, the signal checks direction and speed, transitions safely through Amber and All-Red clearance, turns only the ambulance's lane Green, and automatically reverts once it clears." |
| **3. Anti-Misuse & Monitoring Team** | `0:55 – 1:30` (35 s) | Screen recording of **Control Room Dashboard**: click **Spoof (Bad HMAC)**, **Replay Attack**, **Stationary Misuse**, and **No Active Dispatch**. Show red/amber alerts popping in real time in the Audit Feed. Enter the admin token in the header when prompted, then click **Revoke Token** on `AMB-108` and **Force Normal** on `JUNC-01`, and finally **Export Audit CSV**. | "To prevent misuse, a dedicated control-room team monitors every junction live. Spoofed signatures, replay packets, stationary triggers, and un-dispatched units are automatically blocked and logged. Operators can revoke a compromised ambulance token or override any junction in one click, with full CSV audit history." |
| **4. Impact & Next Steps** | `1:30 – 1:55` (25 s) | Show both PoC units next to laptop with KPI strip visible (`Delay Saved`, `Anomalies Blocked`). Overlay: *"PoC Cost: ₹2,830 (~$34) | Next: Smart City 1-Corridor Pilot"*. | "Our complete PoC costs under ₹3,000, runs safely on 5 volts, and saves an estimated 38 seconds per junction — minutes across a hospital corridor. Next, we're partnering for a closed-road pilot using opto-isolated relays inside existing traffic cabinets. Every second saved saves a life." |

---

## Recording & Upload Checklist
- [ ] Duration is **≤ 2:00** (target **1:50–1:55**).
- [ ] Screen resolution **1080p** (landscape 16:9), crisp audio, no background noise.
- [ ] Show the **actual running product** (dashboard + hardware rig), NOT pitch slides.
- [ ] If filming hardware indoors without GPS lock, keep the Ambulance Unit in **`SIM_GPS` mode**.
- [ ] Upload `.mp4` to Google Drive → set sharing to **"Anyone with the link → Viewer"**.
- [ ] Paste the Drive link into `README.md` Section 7 before zipping the PoC.
- [ ] Test the link in an **incognito/private window**.
