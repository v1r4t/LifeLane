"""Generate visual assets (circuit diagram, architecture diagram, benchmark chart)."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

ROOT = Path(__file__).resolve().parent.parent
HW_DIR = ROOT / "hardware"
ASSETS_DIR = ROOT / "docs" / "assets"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)


def draw_box(ax, x, y, w, h, title, body, fc="#0f172a", ec="#38bdf8", tc="#f8fafc", bc="#cbd5e1", lw=1.8):
    box = patches.FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.15",
        facecolor=fc, edgecolor=ec, linewidth=lw
    )
    ax.add_patch(box)
    ax.text(x + w / 2, y + h - 0.32, title, ha="center", va="top", color=tc, fontsize=10.5, fontweight="bold")
    ax.text(x + w / 2, y + (h - 0.55) / 2 + 0.08, body, ha="center", va="center", color=bc, fontsize=8.3, linespacing=1.35)


def make_architecture_diagram() -> None:
    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=180)
    fig.patch.set_facecolor("#020617")
    ax.set_facecolor("#020617")
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 5.2)
    ax.axis("off")

    ax.text(5.5, 4.82, "LifeLane — Dual-Path Hybrid Architecture", ha="center", color="#f8fafc", fontsize=14.5, fontweight="bold")
    ax.text(5.5, 4.48, "Offline-first 433 MHz LoRa safety path  +  Audited cloud monitoring & anti-misuse path", ha="center", color="#94a3b8", fontsize=9.5)

    draw_box(ax, 0.4, 2.35, 2.8, 1.65, "Ambulance Unit (₹1,800)", "ESP32-WROOM-32\nNEO-M8N GPS (lat/lon/hdg)\nSX1278 LoRa 433 MHz\nHMAC-SHA256 + OLED + BTN", fc="#172554", ec="#60a5fa")
    draw_box(ax, 4.1, 2.35, 2.8, 1.65, "Signal Controller (₹1,030)", "ESP32-WROOM-32\nSX1278 LoRa Receiver\n100 m Geofence + Heading\nAmber->All-Red->Green", fc="#064e3b", ec="#34d399")
    draw_box(ax, 7.8, 2.35, 2.8, 1.65, "4-Way Intersection Rig", "Low-voltage LEDs (PoC)\nOpto-isolated relay (Prod)\n45 s Watchdog Fallback\nAuto-revert to normal cycle", fc="#0f172a", ec="#10b981")

    draw_box(ax, 2.25, 0.35, 3.0, 1.35, "FastAPI + Anti-Misuse Engine", "Active Dispatch Gate\nNonce Replay + HMAC Check\nStationary (<5 km/h) Block", fc="#1e1b4b", ec="#a78bfa")
    draw_box(ax, 5.95, 0.35, 3.0, 1.35, "Dedicated Team Dashboard", "React + Leaflet OSM Map\nLive 100 m Geofence Rings\n1-Click Revoke & CSV Audit", fc="#3b0764", ec="#f472b6")

    # Arrows
    ax.annotate("", xy=(4.06, 3.18), xytext=(3.24, 3.18), arrowprops=dict(arrowstyle="->", color="#34d399", lw=2.4))
    ax.text(3.65, 3.36, "LoRa <200 ms\n(No Internet)", ha="center", color="#6ee7b7", fontsize=7.6, fontweight="bold")

    ax.annotate("", xy=(7.76, 3.18), xytext=(6.94, 3.18), arrowprops=dict(arrowstyle="->", color="#10b981", lw=2.2))
    ax.text(7.35, 3.36, "Safe Phase\nState Machine", ha="center", color="#6ee7b7", fontsize=7.6)

    ax.annotate("", xy=(3.05, 1.74), xytext=(1.8, 2.32), arrowprops=dict(arrowstyle="<->", color="#60a5fa", lw=1.6, ls="--"))
    ax.text(2.0, 1.88, "Wi-Fi / 4G\nTelemetry", ha="center", color="#93c5fd", fontsize=7.4)

    ax.annotate("", xy=(4.45, 1.74), xytext=(5.5, 2.32), arrowprops=dict(arrowstyle="<->", color="#a78bfa", lw=1.6, ls="--"))
    ax.text(5.45, 1.88, "Audit & Revoke", ha="center", color="#c4b5fd", fontsize=7.4)

    ax.annotate("", xy=(5.91, 1.02), xytext=(5.29, 1.02), arrowprops=dict(arrowstyle="<->", color="#f472b6", lw=2.0))
    ax.text(5.6, 1.24, "WS", ha="center", color="#f9a8d4", fontsize=7.4)

    fig.tight_layout(pad=0.3)
    fig.savefig(ASSETS_DIR / "architecture_diagram.png", dpi=180, facecolor="#020617")
    plt.close(fig)


def make_circuit_diagram() -> None:
    fig, ax = plt.subplots(figsize=(11, 5.4), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 5.4)
    ax.axis("off")

    ax.text(5.5, 5.05, "LifeLane — Hardware Wiring Schematic (3.3 V Logic / Safe 5 V PoC)", ha="center", color="#0f172a", fontsize=13.5, fontweight="bold")
    ax.text(5.5, 4.74, "Do NOT feed 5 V into SX1278 LoRa VCC  |  Do NOT wire 230 V AC mains to the PoC", ha="center", color="#b91c1c", fontsize=8.8, fontweight="bold")

    # Left side: Ambulance Unit
    outer_l = patches.FancyBboxPatch((0.3, 0.35), 4.9, 4.15, boxstyle="round,pad=0.05,rounding_size=0.15", facecolor="#eff6ff", edgecolor="#2563eb", lw=1.6)
    ax.add_patch(outer_l)
    ax.text(2.75, 4.25, "UNIT 1: AMBULANCE ON-BOARD UNIT", ha="center", color="#1e3a8a", fontsize=10, fontweight="bold")

    draw_box(ax, 1.9, 1.75, 1.7, 1.75, "ESP32-WROOM-32", "VSPI: 18,19,23\nNSS:5 RST:14\nDIO0:26\nUART2: 16,17\nI2C: 21,22", fc="#1e293b", ec="#0f172a", bc="#e2e8f0", lw=1.5)
    draw_box(ax, 0.48, 2.85, 1.12, 1.05, "SX1278 LoRa", "433 MHz Ra-02\nVCC -> 3V3\nSPI + DIO0", fc="#fef3c7", ec="#d97706", tc="#78350f", bc="#78350f", lw=1.2)
    draw_box(ax, 0.48, 1.35, 1.12, 1.05, "NEO-M8N GPS", "9600 baud\nTX -> GPIO16\nRX -> GPIO17", fc="#dcfce7", ec="#16a34a", tc="#14532d", bc="#14532d", lw=1.2)
    draw_box(ax, 3.9, 2.85, 1.12, 1.05, "OLED 0.96\"", "SSD1306 I2C\nSDA -> GPIO21\nSCL -> GPIO22", fc="#f3e8ff", ec="#9333ea", tc="#581c87", bc="#581c87", lw=1.2)
    draw_box(ax, 3.9, 1.35, 1.12, 1.05, "BTN & LED", "EMRG -> GPIO32\nSIM -> GPIO33\nLED -> GPIO25", fc="#fee2e2", ec="#dc2626", tc="#7f1d1d", bc="#7f1d1d", lw=1.2)
    draw_box(ax, 1.5, 0.55, 2.5, 0.72, "5 V Power Bank (PoC)", "LM2596 12V->5V buck for vehicle", fc="#e2e8f0", ec="#475569", tc="#0f172a", bc="#334155", lw=1.2)

    for (x1, y1, x2, y2, col) in [
        (1.60, 3.35, 1.90, 3.05, "#d97706"),
        (1.60, 1.90, 1.90, 2.25, "#16a34a"),
        (3.90, 3.35, 3.60, 3.05, "#9333ea"),
        (3.90, 1.90, 3.60, 2.25, "#dc2626"),
        (2.75, 1.27, 2.75, 1.75, "#334155"),
    ]:
        ax.plot([x1, x2], [y1, y2], color=col, lw=1.8)

    # RF link arrow
    ax.annotate("", xy=(5.82, 3.35), xytext=(5.18, 3.35), arrowprops=dict(arrowstyle="<->", color="#16a34a", lw=2.5))
    ax.text(5.5, 3.62, "433 MHz\nLoRa", ha="center", color="#15803d", fontsize=8, fontweight="bold")

    # Right side: Signal Unit
    outer_r = patches.FancyBboxPatch((5.8, 0.35), 4.9, 4.15, boxstyle="round,pad=0.05,rounding_size=0.15", facecolor="#ecfdf5", edgecolor="#059669", lw=1.6)
    ax.add_patch(outer_r)
    ax.text(8.25, 4.25, "UNIT 2: TRAFFIC SIGNAL CONTROLLER", ha="center", color="#065f46", fontsize=10, fontweight="bold")

    draw_box(ax, 7.35, 1.75, 1.75, 1.75, "ESP32-WROOM-32", "VSPI: 18,19,23\nNSS:5 RST:14\nDIO0:26\n12x LED Outputs\n220 Ω -> GND", fc="#1e293b", ec="#0f172a", bc="#e2e8f0", lw=1.5)
    draw_box(ax, 5.98, 2.85, 1.12, 1.05, "SX1278 LoRa", "433 MHz Ra-02\nVCC -> 3V3\nSyncWord 0xA5", fc="#fef3c7", ec="#d97706", tc="#78350f", bc="#78350f", lw=1.2)
    draw_box(ax, 5.98, 1.35, 1.12, 1.05, "Opto-Relay", "(Prod Optional)\nDry-contact to\ntraffic cabinet", fc="#e0f2fe", ec="#0284c7", tc="#0c4a6e", bc="#0c4a6e", lw=1.2)
    draw_box(ax, 9.38, 2.85, 1.14, 1.05, "N & E LEDs", "N: 13, 12, 27\nE: 25, 33, 32\n(R / Y / G)", fc="#f1f5f9", ec="#475569", tc="#0f172a", bc="#334155", lw=1.2)
    draw_box(ax, 9.38, 1.35, 1.14, 1.05, "S & W LEDs", "S:  4, 16, 17\nW: 21, 22, 15\n(R / Y / G)", fc="#f1f5f9", ec="#475569", tc="#0f172a", bc="#334155", lw=1.2)
    draw_box(ax, 7.0, 0.55, 2.5, 0.72, "5 V USB Adapter (PoC)", "Common GND across all LEDs", fc="#e2e8f0", ec="#475569", tc="#0f172a", bc="#334155", lw=1.2)

    for (x1, y1, x2, y2, col) in [
        (7.10, 3.35, 7.35, 3.05, "#d97706"),
        (7.10, 1.90, 7.35, 2.25, "#0284c7"),
        (9.38, 3.35, 9.10, 3.05, "#475569"),
        (9.38, 1.90, 9.10, 2.25, "#475569"),
        (8.25, 1.27, 8.25, 1.75, "#334155"),
    ]:
        ax.plot([x1, x2], [y1, y2], color=col, lw=1.8)

    fig.tight_layout(pad=0.3)
    fig.savefig(HW_DIR / "circuit_diagram.png", dpi=180, facecolor="#ffffff")
    plt.close(fig)


def make_benchmark_chart() -> None:
    bench_file = ROOT / "simulator" / "benchmark_results.json"
    if not bench_file.exists():
        print("[WARN] benchmark_results.json missing, skipping chart")
        return
    data = json.loads(bench_file.read_text(encoding="utf-8"))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.2), dpi=180)
    fig.patch.set_facecolor("#0f172a")

    # Left: Delay comparison per 4-way junction
    labels = ["Normal 4-Way\nCycle (avg)", "LifeLane\n(Amber+All-Red)"]
    vals = [data["estimated_wait_without_preemption_s"], data["estimated_wait_with_lifelane_s"]]
    bars = ax1.bar(labels, vals, color=["#ef4444", "#10b981"], width=0.52, edgecolor="#f8fafc", linewidth=0.8)
    ax1.set_facecolor("#1e293b")
    ax1.set_ylabel("Seconds at Junction", color="#e2e8f0", fontsize=10)
    ax1.set_title("Est. Ambulance Wait per Junction", color="#f8fafc", fontsize=11.5, fontweight="bold")
    ax1.tick_params(colors="#cbd5e1")
    ax1.set_ylim(0, 54)
    ax1.grid(axis="y", color="#334155", linestyle="--", alpha=0.5)
    for b, v in zip(bars, vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.0f} s", ha="center", color="#f8fafc", fontsize=10.5, fontweight="bold")
    ax1.text(0.5, 0.84, "−38 s (~88% wait reduction*)", transform=ax1.transAxes, ha="center", color="#6ee7b7", fontsize=9, fontweight="bold")

    # Right: Scenario verification pass rate
    passed = data["passed_scenarios"]
    total = data["total_scenarios"]
    cats = ["Auth &\nGeofence", "Anti-Spoof\n/ Replay", "Misuse\nBlocks", "Multi-Amb\nFCFS"]
    # Derive counts directly from outcomes
    outcomes = {o["scenario"]: o["passed"] for o in data["outcomes"]}
    counts = [
        sum(bool(outcomes.get(k)) for k in ["approach_outside_189m", "enter_geofence_87m", "moving_away_ignored"]) / 3 * 100,
        sum(bool(outcomes.get(k)) for k in ["replay_attack_blocked", "spoof_hmac_blocked", "unknown_id_blocked"]) / 3 * 100,
        sum(bool(outcomes.get(k)) for k in ["no_dispatch_blocked", "stationary_misuse_blocked", "revoked_device_blocked"]) / 3 * 100,
        100.0 if outcomes.get("multi_ambulance_queued") else 0.0,
    ]
    bars2 = ax2.bar(cats, counts, color="#38bdf8", width=0.55, edgecolor="#f8fafc", linewidth=0.8)
    ax2.set_facecolor("#1e293b")
    ax2.set_ylabel("Test Pass Rate (%)", color="#e2e8f0", fontsize=10)
    ax2.set_title(f"PoC Engine Verification ({passed}/{total} Passed)", color="#f8fafc", fontsize=11.5, fontweight="bold")
    ax2.tick_params(colors="#cbd5e1")
    ax2.set_ylim(0, 118)
    ax2.grid(axis="y", color="#334155", linestyle="--", alpha=0.5)
    for b, v in zip(bars2, counts):
        ax2.text(b.get_x() + b.get_width() / 2, v + 2.5, f"{v:.0f}%", ha="center", color="#f8fafc", fontsize=9.5, fontweight="bold")

    fig.text(0.5, 0.01, f"*Modeled on 90 s 4-way cycle clearance vs 3 s amber + 2 s all-red transition. Engine latency: {data['avg_beacon_processing_ms']:.4f} ms/beacon.", ha="center", color="#94a3b8", fontsize=8)
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    fig.savefig(ASSETS_DIR / "benchmark_chart.png", dpi=180, facecolor="#0f172a")
    plt.close(fig)


if __name__ == "__main__":
    make_architecture_diagram()
    make_circuit_diagram()
    make_benchmark_chart()
    print("Generated architecture_diagram.png, circuit_diagram.png, and benchmark_chart.png")
