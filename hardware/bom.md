# Hardware Bill of Materials (BoM) — LifeLane

## PoC Prototype Cost (1 Ambulance + 1 Four-Way Junction)

- **Core PoC Total (safe 5 V low-voltage build):** **₹2,830 (~$34.00)**
  - Ambulance Unit: **₹1,800 (~$21.60)**
  - Traffic Signal Unit: **₹1,030 (~$12.40)**
- **Optional Production Upgrades (documented, not required for bench PoC):**
  - 4-ch Opto-isolated Relay (cabinet dry-contact interface): ₹180 (~$2.15)
  - A7670C 4G LTE Module (replaces Wi-Fi hotspot): ₹1,150 (~$13.80)
  - ATECC608A Secure Element (hardware key vault): ₹120 (~$1.45)

See [bom.csv](bom.csv) for line-item pricing, specs, and supplier notes.

## Per-Junction Deployment Estimate (City Scale)
| Item | Est. Cost per Unit |
| :--- | :--- |
| Ambulance On-Board Unit (with 4G + secure element + enclosure) | ₹3,100 (~$37) |
| Traffic Signal Roadside Unit (with opto-relay + IP65 box + PSU) | ₹2,400 (~$29) |
| Cloud Backend & Dashboard (shared across 100+ junctions) | ~₹35/junction/month |

> **Safety Note:** The PoC uses strictly 5 V DC power and low-current LEDs. It does **not** connect directly to 230 V AC mains traffic lamps. Real-world retrofits connect via opto-isolated dry-contact preemption inputs inside existing traffic controller cabinets.
