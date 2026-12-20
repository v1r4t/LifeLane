"""Build submission-ready .docx (Card 01, Card 03) and .pptx (Card 04) files."""
from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from pptx import Presentation
from pptx.dml.color import RGBColor as PptRGB
from pptx.util import Inches as PptInches, Pt as PptPt
from pptx.enum.text import PP_ALIGN

ROOT = Path(__file__).resolve().parent.parent
SUB_DIR = ROOT / "submissions"
SUB_DIR.mkdir(parents=True, exist_ok=True)
ASSETS = ROOT / "docs" / "assets"
BENCH = json.loads((ROOT / "simulator" / "benchmark_results.json").read_text(encoding="utf-8"))


def _docx_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_heading(text, level=level)
    for run in p.runs:
        run.font.color.rgb = RGBColor(0x06, 0x5F, 0x46) if level <= 2 else RGBColor(0x0F, 0x17, 0x2A)


def build_card01_docx() -> Path:
    doc = Document()
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = title.add_run("LifeLane — Card 01: Idea Submission")
    r.bold = True
    r.font.size = Pt(20)
    r.font.color.rgb = RGBColor(0x06, 0x5F, 0x46)

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    rs = sub.add_run("Audited 100 m Ambulance Traffic Signal Preemption with Dedicated Control-Room Oversight")
    rs.italic = True
    rs.font.size = Pt(11)
    rs.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    sections = [
        ("1. Theme", "[SELECT MATCHING THEME FROM HACKATHON PORTAL — e.g., Smart Traffic Management / Emergency Response & Golden-Hour Safety / Road Safety Technology]"),
        ("2. Problem Definition", "Emergency ambulances routinely lose 30–90 seconds stuck at red lights at urban signalized intersections, cutting directly into the 60-minute Golden Hour needed to save road-crash victims. Manual green-corridor policing cannot scale across cities, while naive RF preemption buttons are vulnerable to false triggers, wrong-lane switching, sudden red-light snap collisions, and unauthorized misuse."),
        ("3. Road Users and Place", "• Who gets hurt: Critically injured road-crash victims (two-wheeler riders, pedestrians, young adults aged 18–45), emergency trauma/cardiac patients inside ambulances, and cross-traffic commuters exposed to sudden intersection conflicts.\n• Where: Dense urban 4-way signalized junctions and hospital approach corridors.\n• When: Peak commute hours, un-policed night-time junctions, and heavy-congestion periods."),
        ("4. Proposed Solution", "LifeLane connects an ambulance on-board unit (ESP32 + NEO-M8N GPS + 433 MHz LoRa) to a traffic-signal controller (ESP32 + LoRa + relay/LED interface) monitored by a dedicated control-room dashboard. When a dispatched ambulance enters a 100-meter geofence moving toward the junction, the controller verifies its cryptographic signature and approach lane, runs a safe transition (Amber → All-Red → Emergency Green), holds Red on all cross-lanes, and logs every action for live human oversight."),
        ("5. Novelty", "Unlike basic 100 m radius sensor prototypes, LifeLane combines four safeguards in one ₹2,830 PoC:\n1. Directional geofencing (100 m Haversine + GPS heading vector + speed > 5 km/h) so parked or departing vehicles never trigger signals.\n2. Dual-path offline resilience: 433 MHz LoRa handles safety-critical switching (<200 ms) even with zero cellular/internet coverage.\n3. Fail-safe phase machine: Amber + All-Red clearance + 45 s watchdog auto-revert + multi-ambulance FCFS queuing.\n4. Anti-misuse by design: HMAC-SHA256 signed beacons, monotonic nonce replay guard, active-dispatch authorization gate, anomaly alerts, 1-click token revoke / force-normal override, and hash-chained, tamper-evident CSV audit logs."),
        ("6. Road Safety Impact", "• Target outcome: Reduce average ambulance wait at signalized junctions from ~43 s (90 s 4-way cycle) to ~5 s (safe Amber + All-Red clearance) — recovering ~38 seconds per junction (~3–5 min across a 5–8 junction hospital corridor) inside the Golden Hour.\n• How we measure it: Preemption response latency (ms), delay saved per junction (s), misuse/spoof rejection rate (%), and zero simultaneous conflicting greens.\n"
         f"• PoC verification: {BENCH['passed_scenarios']}/{BENCH['total_scenarios']} simulated scenarios passed at {BENCH['avg_beacon_processing_ms']} ms avg backend latency."),
    ]

    for heading, body in sections:
        _docx_heading(doc, heading, level=2)
        p = doc.add_paragraph(body)
        p.paragraph_format.space_after = Pt(6)

    _docx_heading(doc, "7. Evidence (MoRTH Road Accidents in India)", level=2)
    tbl = doc.add_table(rows=4, cols=3)
    tbl.style = "Light Grid Accent 1"
    hdr = ["Metric", "2022", "2023"]
    for i, h in enumerate(hdr):
        tbl.rows[0].cells[i].text = h
    rows = [
        ("Total Road Accidents", "4,61,312", "4,80,583"),
        ("Total Fatalities", "1,68,491 (~19/hr)", "1,72,890"),
        ("Total Injuries", "4,43,366", "4,62,825"),
    ]
    for r_idx, row in enumerate(rows, start=1):
        for c_idx, val in enumerate(row):
            tbl.rows[r_idx].cells[c_idx].text = val
    doc.add_paragraph(
        "Young adults aged 18–45 accounted for 66.5% of victims in 2022; two-wheeler riders (44.5%) and pedestrians (19.5%) formed the largest fatality groups. "
        "MoRTH notes that rapid definitive trauma care within the 60-minute Golden Hour can avert nearly half of avoidable deaths. "
        "Sources: MoRTH 'Road Accidents in India' 2022 & 2023 reports; PIB India."
    )

    _docx_heading(doc, "8. Feasibility", level=2)
    doc.add_paragraph(
        "• Who deploys it: Municipal Traffic Police / Smart City Integrated Command & Control Centres (ICCC) partnering with 108/EMRI & hospital ambulance fleets.\n"
        "• Rough cost: Benchtop PoC (1 ambulance + 1 four-way junction) = ₹2,830 (~$34) using safe 5 V low-voltage hardware. "
        "City-scale retrofit ≈ ₹3,100 (~$37) per ambulance (4G LTE + ATECC608A) and ₹2,400 (~$29) per junction (opto-isolated dry-contact cabinet interface) + ~₹35/junction/month shared cloud.\n"
        "• Pilot readiness: Complete reproducible software + firmware + wiring repository included in Card 02 PoC ZIP."
    )

    if (ASSETS / "architecture_diagram.png").exists():
        _docx_heading(doc, "System Architecture Overview", level=2)
        doc.add_picture(str(ASSETS / "architecture_diagram.png"), width=Inches(6.2))

    out = SUB_DIR / "01_Idea_Submission.docx"
    doc.save(out)
    return out


def build_card03_docx() -> Path:
    doc = Document()
    title = doc.add_heading("LifeLane — Card 03: Demo Video Script (≤ 2 Min)", level=1)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph("Target duration: 1:55 | Landscape 1080p | Show the working product (NOT slides) | Upload to Google Drive with 'Anyone with link can view'.")

    tbl = doc.add_table(rows=5, cols=3)
    tbl.style = "Light Grid Accent 1"
    for i, h in enumerate(["Time", "Visual (What to Film)", "Voiceover"]):
        tbl.rows[0].cells[i].text = h
    data = [
        ("0:00 – 0:20\n(Problem)", "Traffic / red-light ambulance delay clip (or model road blocked by red LEDs). Text overlay: '1,72,890 deaths/yr • Golden Hour = 60 min'.", "In India, over 1.72 lakh lives are lost on roads every year. Every red light steals 30–90 seconds from an ambulance inside the Golden Hour—and simple RF remotes get misused."),
        ("0:20 – 0:55\n(Working Solution)", "Side-by-side: Ambulance ESP32 + 4-way LED rig + live Leaflet dashboard. Run 'Normal Emergency' scenario. Zoom in on Amber -> All-Red -> Green.", "LifeLane broadcasts an HMAC-signed 433 MHz LoRa beacon—works even offline. Inside 100 m, the signal verifies direction and speed, transitions safely through Amber and All-Red, turns only the ambulance's lane Green, and auto-reverts."),
        ("0:55 – 1:30\n(Anti-Misuse Demo)", "Click Spoof, Replay, Stationary Misuse, and No Active Dispatch. Show real-time alerts. Enter the admin token when prompted, then click Revoke Token, Force Normal, and Export Audit CSV.", "A dedicated control-room team monitors every junction live. Spoofed signatures, replays, stationary triggers, and un-dispatched units are blocked and logged. Operators can revoke a token or override any signal in one click."),
        ("1:30 – 1:55\n(Impact & Next)", "Hardware units + laptop KPI strip visible. Overlay: 'PoC: ₹2,830 (~$34) • ~38 s saved/junction • Next: Corridor Pilot'.", "Our safe 5-volt PoC costs under ₹3,000 and saves an estimated 38 seconds per junction—minutes across a hospital corridor. Next is a closed-road municipal pilot. Every second saved saves a life."),
    ]
    for idx, row in enumerate(data, start=1):
        for c, val in enumerate(row):
            tbl.rows[idx].cells[c].text = val

    out = SUB_DIR / "03_Demo_Video_Script.docx"
    doc.save(out)
    return out


# ---------- Card 04: 10-Slide Widescreen Pitch Deck (.pptx) ----------
BG_DARK = PptRGB(0x02, 0x06, 0x17)
CARD_BG = PptRGB(0x0F, 0x17, 0x2A)
ACCENT = PptRGB(0x10, 0xB9, 0x81)
SKY = PptRGB(0x38, 0xBD, 0xF8)
WHITE = PptRGB(0xF8, 0xFA, 0xFC)
MUTED = PptRGB(0x94, 0xA3, 0xB8)
RED = PptRGB(0xF4, 0x3F, 0x5E)


def _set_bg(slide, color=BG_DARK) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_textbox(slide, left, top, width, height, text, size=14, color=WHITE, bold=False, align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(PptInches(left), PptInches(top), PptInches(width), PptInches(height))
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.size = PptPt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    return box


def _add_card(slide, left, top, width, height, title, body, accent=ACCENT, body_size=12.5):
    shape = slide.shapes.add_shape(1, PptInches(left), PptInches(top), PptInches(width), PptInches(height))  # rectangle
    shape.fill.solid()
    shape.fill.fore_color.rgb = CARD_BG
    shape.line.color.rgb = accent
    shape.line.width = PptPt(1.5)
    _add_textbox(slide, left + 0.22, top + 0.16, width - 0.44, 0.42, title, size=14, color=accent, bold=True)
    _add_textbox(slide, left + 0.22, top + 0.60, width - 0.44, height - 0.72, body, size=body_size, color=WHITE)


def _header(slide, kicker: str, title: str):
    _set_bg(slide)
    _add_textbox(slide, 0.6, 0.30, 12.1, 0.32, kicker.upper(), size=11, color=ACCENT, bold=True)
    _add_textbox(slide, 0.6, 0.58, 12.1, 0.65, title, size=27, color=WHITE, bold=True)


def build_card04_pptx() -> Path:
    prs = Presentation()
    prs.slide_width = PptInches(13.333)
    prs.slide_height = PptInches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1 — Novelty First (explicit Card 04 requirement!)
    s = prs.slides.add_slide(blank)
    _set_bg(s)
    _add_textbox(s, 0.8, 0.75, 11.7, 0.4, "LIFELANE  •  NOVELTY FIRST", size=14, color=ACCENT, bold=True)
    _add_textbox(s, 0.8, 1.25, 11.7, 1.2, "Not a Blind RF Button:\nAudited, Fail-Safe Ambulance Preemption", size=38, color=WHITE, bold=True)
    _add_textbox(s, 0.8, 2.8, 11.0, 0.8, "Why simple 100 m sensors fail on real roads — and the 4 innovations that make LifeLane safe, spoof-proof, and deployable under ₹3,000.", size=17, color=MUTED)
    novs = [
        ("1. Directional 100 m Geofence", "Haversine radius + GPS heading vector + speed > 5 km/h. Ignores parked or departing ambulances."),
        ("2. Offline-First Dual Path", "433 MHz LoRa switches signals in <200 ms with zero internet; Wi-Fi/4G feeds audit dashboard."),
        ("3. Safe Clearance Sequence", "Never snaps Green → Red. Enforces Amber → All-Red → Green + 45 s watchdog auto-revert."),
        ("4. Anti-Misuse by Design", "HMAC-SHA256, nonce replay guard, active-dispatch gate, 1-click revoke & CSV audit log."),
    ]
    for i, (t, b) in enumerate(novs):
        _add_card(s, 0.8 + (i % 2) * 5.95, 3.85 + (i // 2) * 1.55, 5.7, 1.35, t, b, accent=ACCENT if i % 2 == 0 else SKY, body_size=12)

    # Slide 2 — The Solution & Who Uses It
    s = prs.slides.add_slide(blank)
    _header(s, "02  •  The Solution", "Dual-Path Hybrid Architecture: Edge Speed + Human Oversight")
    if (ASSETS / "architecture_diagram.png").exists():
        s.shapes.add_picture(str(ASSETS / "architecture_diagram.png"), PptInches(0.6), PptInches(1.38), width=PptInches(8.55))
    _add_card(s, 9.35, 1.42, 3.35, 1.28, "EMS / 108 Drivers", "Press emergency toggle once; OLED confirms signed LoRa TX.", SKY, 11.5)
    _add_card(s, 9.35, 2.86, 3.35, 1.28, "Signal Edge Unit", "Validates HMAC, distance & lane offline; runs safe phase machine.", ACCENT, 11.5)
    _add_card(s, 9.35, 4.30, 3.35, 1.38, "Monitoring Team", "Live Leaflet map, active-dispatch gate, anomaly alerts, 1-click revoke.", PptRGB(0xF4, 0x72, 0xB6), 11.5)
    _add_textbox(s, 0.6, 5.85, 12.1, 0.8, "Core problem solved (MoRTH 2023): 4,80,583 road accidents & 1,72,890 deaths/yr in India (66.5% ages 18–45 in 2022). Every red light steals 30–90 s from the 60-min Golden Hour.", size=13.5, color=MUTED)

    # Slide 3 — Anti-Misuse & Safety Gates
    s = prs.slides.add_slide(blank)
    _header(s, "02b  •  Dedicated Team Monitoring", "Five Security & Safety Gates Prevent Misuse")
    gates = [
        ("Gate 1: HMAC-SHA256", "Per-ambulance secret signs every beacon. Rogue RF transmitters rejected immediately."),
        ("Gate 2: Nonce Replay Guard", "Monotonic sequence counter rejects captured and replayed packets."),
        ("Gate 3: Active Dispatch Only", "Priority activates ONLY when control room marks ambulance ACTIVE_DISPATCH."),
        ("Gate 4: Speed & Direction", "Blocks stationary triggers (<5 km/h) and ambulances already moving away."),
        ("Gate 5: Audit & Kill-Switch", "Every trigger logged in SQLite (CSV export). 1-click Revoke Token & Force Normal."),
    ]
    for i, (t, b) in enumerate(gates):
        col = i % 3
        row = i // 3
        w = 3.85 if row == 0 else 5.88
        x = 0.6 + col * 4.1 if row == 0 else 0.6 + col * 6.18
        _add_card(s, x, 1.55 + row * 2.15, w, 1.85, t, b, accent=RED if i in (0, 1) else ACCENT, body_size=13)
    _add_textbox(s, 0.6, 6.05, 12.1, 0.6, "Safe Hardware Principle: 5 V DC low-voltage bench PoC; real-world cabinets interface ONLY through opto-isolated dry-contact relays.", size=13, color=SKY, bold=True)

    # Slide 4 — Current Stage (Working PoC)
    s = prs.slides.add_slide(blank)
    _header(s, "03  •  Current Stage", "Working Hardware + Software Proof of Concept (Reproducible Repo)")
    if (ROOT / "hardware" / "circuit_diagram.png").exists():
        s.shapes.add_picture(str(ROOT / "hardware" / "circuit_diagram.png"), PptInches(0.6), PptInches(1.45), width=PptInches(8.2))
    _add_card(s, 9.0, 1.45, 3.7, 4.05, "What Is Built Today", "• ESP32 Ambulance firmware (GPS + LoRa + HMAC + SIM_GPS)\n\n• ESP32 4-way Signal firmware (safe state machine + watchdog)\n\n• FastAPI + SQLite + WebSocket backend\n\n• React + Leaflet OSM live control room dashboard\n\n• 12-scenario simulator + pytest suite\n\n• BoM CSV, wiring schematic & Wokwi JSON", ACCENT, 12)
    _add_textbox(s, 0.6, 5.95, 12.1, 0.6, f"Status: Working Software + Hardware Firmware PoC (tested on {BENCH['passed_scenarios']}/{BENCH['total_scenarios']} automated scenarios; zero paid API keys required).", size=13.5, color=MUTED)

    # Slide 5 — Road Safety Impact & Measured Results
    s = prs.slides.add_slide(blank)
    _header(s, "04  •  Road Safety Impact", "Measured Results & Golden-Hour Outcome")
    if (ASSETS / "benchmark_chart.png").exists():
        s.shapes.add_picture(str(ASSETS / "benchmark_chart.png"), PptInches(0.6), PptInches(1.45), width=PptInches(12.1))
    _add_textbox(
        s, 0.6, 6.40, 12.1, 0.7,
        f"Measured: {BENCH['passed_scenarios']}/{BENCH['total_scenarios']} scenarios passed  •  "
        f"Avg latency: {BENCH['avg_beacon_processing_ms']} ms/beacon ({BENCH['throughput_beacons_per_sec']} beacons/s)  •  "
        f"Est. saved: ~38 s/junction (~3–5 min across a 5–8 junction corridor).",
        size=13.5, color=ACCENT, bold=True, align=PP_ALIGN.CENTER,
    )

    # Slide 6 — Evidence & Problem Depth
    s = prs.slides.add_slide(blank)
    _header(s, "Evidence  •  MoRTH Data", "Why Every Second at Urban Junctions Matters")
    stats = [
        ("4,80,583", "Road accidents in India (2023)", SKY),
        ("1,72,890", "Lives lost in 2023 (~19 deaths/hr in 2022)", RED),
        ("66.5%", "Victims aged 18–45 years (MoRTH 2022)", PptRGB(0xF5, 0x9E, 0x0B)),
        ("60 min", "Golden Hour window for trauma survival", ACCENT),
    ]
    for i, (num, label, col) in enumerate(stats):
        _add_card(s, 0.6 + (i % 2) * 6.15, 1.55 + (i // 2) * 2.05, 5.9, 1.75, num, label, col, 16)
    _add_textbox(s, 0.6, 5.95, 12.1, 0.8, "Sources: Ministry of Road Transport & Highways (MoRTH) 'Road Accidents in India' 2022 & 2023 reports; PIB India. Two-wheeler riders (44.5%) and pedestrians (19.5%) face the highest fatality share.", size=12.5, color=MUTED)

    # Slide 7 — Feasibility & Adoption
    s = prs.slides.add_slide(blank)
    _header(s, "05  •  Feasibility & Adoption", "Affordable Retrofit — Zero Traffic-Lamp Rewiring")
    _add_card(s, 0.6, 1.55, 3.85, 3.6, "PoC Build Cost", "₹2,830 (~$34) total\n\n• Ambulance Unit: ₹1,800\n  (ESP32 + NEO-M8N + LoRa + OLED)\n\n• Signal Rig: ₹1,030\n  (ESP32 + LoRa + 12 LEDs)\n\nSafe 5 V DC power only.", ACCENT, 13)
    _add_card(s, 4.74, 1.55, 3.85, 3.6, "City Retrofit Estimate", "• Per Ambulance: ~₹3,100 ($37)\n  (adds 4G LTE + ATECC608A)\n\n• Per Junction: ~₹2,400 ($29)\n  (IP65 box + opto-relay)\n\n• Shared Cloud: ~₹35/junc/mo\n  (OpenStreetMap = ₹0 license).", SKY, 13)
    _add_card(s, 8.88, 1.55, 3.85, 3.6, "Who Deploys It", "• Smart City ICCC\n\n• Municipal Traffic Police\n\n• 108 / EMRI & Hospital Fleets\n\nPilot hooks into existing cabinet dry-contact preemption pins.", PptRGB(0xA7, 0x8B, 0xFA), 13)
    _add_textbox(s, 0.6, 5.55, 12.1, 0.7, "Known limitations documented transparently in README §6: urban-canyon GPS drift, physical queue spillover, multi-ambulance FCFS delay, and dev-board key storage.", size=12.5, color=MUTED)

    # Slide 8 — Scalability
    s = prs.slides.add_slide(blank)
    _header(s, "06  •  Scalability", "From One Intersection to District & State Corridors")
    tiers = [
        ("1 Junction\n(PoC Today)", "ESP32 + LoRa + SQLite + single React control screen.\nCost: ₹2,830", ACCENT),
        ("1 Hospital Corridor\n(5–10 Junctions)", "Green-wave daisy chain; opto-relay dry-contact retrofit; closed-road trial.", SKY),
        ("District / State\n(100+ Junctions)", "PostgreSQL + PostGIS, clustered MQTT, 4G LTE A7670C, ATECC608A key vault, AIS-125 fleet sync.", PptRGB(0xF4, 0x72, 0xB6)),
    ]
    for i, (t, b, col) in enumerate(tiers):
        _add_card(s, 0.6 + i * 4.15, 1.9, 3.85, 3.2, t, b, col, 13.5)
    _add_textbox(s, 0.6, 5.6, 12.1, 0.8, f"Low-bandwidth design: Each signed beacon is <180 bytes. Measured backend throughput: {BENCH['throughput_beacons_per_sec']} beacons/sec on commodity hardware.", size=14, color=WHITE, align=PP_ALIGN.CENTER)

    # Slide 9 — Team
    s = prs.slides.add_slide(blank)
    _header(s, "07  •  Team", "Who Built LifeLane  (Update Names Before Exporting)")
    members = [
        ("[Member 1]", "Embedded, Firmware & Backend Lead\nESP32 ambulance + signal firmware, LoRa 433 MHz link, HMAC/replay engine, FastAPI + SQLite + WebSocket backend, security gates."),
        ("[Member 2]", "Frontend, Simulation & Docs Lead\nReact + Leaflet control room, scenario controls, CSV audit export, benchmark simulator, pytest suite, BoM/cost model, Card 01/03/04 write-ups and demo script."),
    ]
    for i, (name, role) in enumerate(members):
        _add_card(s, 0.6 + (i % 2) * 6.15, 1.65 + (i // 2) * 2.15, 5.9, 1.85, name, role, ACCENT if i % 2 == 0 else SKY, 13)

    # Slide 10 — Roadmap & Support Needed
    s = prs.slides.add_slide(blank)
    _header(s, "08  •  Roadmap & Ask", "Next Steps to Real-Road Pilot")
    phases = [
        ("Month 1–2\nBench & Campus", "Verify LoRa range (100–500 m), urban GPS jitter, and multi-ambulance priority tiers on closed campus roads.", ACCENT),
        ("Month 3–5\n5-Junction Pilot", "Install IP65 units with opto-relays in partner traffic cabinets; run supervised shadow-mode logging with Traffic Police.", SKY),
        ("Month 6–12\nCity Rollout", "Integrate with 108/EMRI CAD dispatch APIs & Smart City ICCC; add AIS-125 fleet certification & ATECC608A chips.", PptRGB(0xF5, 0x9E, 0x0B)),
    ]
    for i, (t, b, col) in enumerate(phases):
        _add_card(s, 0.6 + i * 4.15, 1.65, 3.85, 2.75, t, b, col, 12.5)
    _add_card(s, 0.6, 4.75, 12.13, 1.65, "Support Needed", "• Mentorship from Traffic Police / Smart City ICCC engineers for cabinet dry-contact specs\n• Closed-road test corridor access & partnership with a local 108/hospital ambulance unit\n• Micro-grant (~₹25,000–50,000) to build 5 weatherproof IP65 pilot units", WHITE, 13)

    out = SUB_DIR / "04_Pitch_Deck.pptx"
    prs.save(out)
    return out


if __name__ == "__main__":
    p1 = build_card01_docx()
    p3 = build_card03_docx()
    p4 = build_card04_pptx()
    print(f"Built:\n  {p1}\n  {p3}\n  {p4} ({p4.stat().st_size / 1024:.1f} KB)")
