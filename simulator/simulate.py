"""LifeLane Route Simulator & Benchmark Runner.

Runs all 12 evaluation scenarios directly against the PreemptionEngine (offline),
prints measured results, and writes simulator/benchmark_results.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from engine import PreemptionEngine, sign_beacon  # noqa: E402


def make_packet(engine: PreemptionEngine, amb_id: str, lat: float, lon: float, heading: float, speed: float, nonce: int, emergency: bool = True, tamper: bool = False) -> dict:
    secret = engine.ambulances[amb_id]["secret"]
    ts = int(time.time())
    sig = sign_beacon(secret, amb_id, lat, lon, heading, speed, ts, nonce, emergency)
    if tamper:
        sig = "bad0deadbeef0000"
    return {
        "amb_id": amb_id,
        "lat": lat,
        "lon": lon,
        "heading": heading,
        "speed_kmh": speed,
        "ts": ts,
        "nonce": nonce,
        "emergency": emergency,
        "sig": sig,
    }


def run_benchmark() -> dict:
    eng = PreemptionEngine()
    latencies_ms = []
    outcomes = []

    def step(label: str, pkt: dict, expected_reason: str, engine: PreemptionEngine | None = None, now: float | None = None):
        engine = engine or eng
        t0 = time.perf_counter()
        res, alerts = engine.process_beacon(pkt, now=now)
        ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(ms)
        passed = res["reason"] == expected_reason
        outcomes.append({
            "scenario": label,
            "expected": expected_reason,
            "actual": res["reason"],
            "passed": passed,
            "distance_m": res.get("distance_m"),
            "processing_ms": round(ms, 3),
            "alert_types": [a["event_type"] for a in alerts],
        })

    # 1. Outside geofence (~189 m south)
    step("approach_outside_189m", make_packet(eng, "AMB-108", 11.01510, 76.95580, 0.0, 38.0, 1), "OUTSIDE_GEOFENCE")
    # 2. Enters 100 m geofence (~87 m south, heading North toward junction)
    step("enter_geofence_87m", make_packet(eng, "AMB-108", 11.01602, 76.95580, 0.0, 34.0, 2), "PREEMPT_AUTHORIZED")
    # 3. Replay identical packet (nonce 2 <= 2)
    step("replay_attack_blocked", make_packet(eng, "AMB-108", 11.01602, 76.95580, 0.0, 34.0, 2), "REPLAY_NONCE")
    # 4. Spoofed HMAC signature
    step("spoof_hmac_blocked", make_packet(eng, "AMB-108", 11.01620, 76.95580, 0.0, 34.0, 3, tamper=True), "INVALID_HMAC")
    # 5. Moving away after passing junction (north of JUNC-01 heading North)
    step("moving_away_ignored", make_packet(eng, "AMB-108", 11.01725, 76.95580, 0.0, 35.0, 4), "MOVING_AWAY")
    # 6. Multi-ambulance FCFS conflict (AMB-102 arrives from West while AMB-108 holds JUNC-01)
    step("multi_ambulance_queued", make_packet(eng, "AMB-102", 11.01680, 76.95510, 90.0, 32.0, 1), "QUEUED_BEHIND_ACTIVE")
    # 7. Unknown device ID
    pkt_unknown = {"amb_id": "ROGUE-01", "lat": 11.0162, "lon": 76.9558, "heading": 0.0, "speed_kmh": 35.0, "ts": int(time.time()), "nonce": 1, "emergency": True, "sig": "abcd"}
    step("unknown_id_blocked", pkt_unknown, "UNKNOWN_DEVICE")
    # 8. No active dispatch (AMB-999)
    step("no_dispatch_blocked", make_packet(eng, "AMB-999", 11.01620, 76.95580, 0.0, 34.0, 1), "NO_ACTIVE_DISPATCH")
    # 9. Stationary misuse (<5 km/h)
    eng.force_normal("JUNC-01")
    step("stationary_misuse_blocked", make_packet(eng, "AMB-108", 11.01625, 76.95580, 0.0, 0.4, 5), "STATIONARY_TRIGGER")
    # 10. Revoked device
    eng.ambulances["AMB-108"]["revoked"] = True
    step("revoked_device_blocked", make_packet(eng, "AMB-108", 11.01625, 76.95580, 0.0, 35.0, 6), "DEVICE_REVOKED")

    # 11. FCFS queue promotion: a second ambulance waits, then is promoted when the holder clears.
    eng_q = PreemptionEngine()
    t_q = time.time()
    held, _ = eng_q.process_beacon(make_packet(eng_q, "AMB-108", 11.01602, 76.95580, 0.0, 34.0, 1), now=t_q)
    assert held["reason"] == "PREEMPT_AUTHORIZED"
    queued, _ = eng_q.process_beacon(make_packet(eng_q, "AMB-102", 11.01680, 76.95510, 90.0, 32.0, 1), now=t_q)
    assert queued["reason"] == "QUEUED_BEHIND_ACTIVE"
    t_r1 = t_q + eng_q.HOLD_TIMEOUT_S + 0.1  # holder link lost -> AMBER -> ALL_RED
    eng_q.tick(t_r1)
    t_r2 = t_r1 + eng_q.ALL_RED_DURATION_S + 0.1  # ALL_RED -> GREEN
    eng_q.tick(t_r2)
    t_r3 = t_r2 + 0.1  # holder link timeout -> revert + FCFS promote AMB-102 (amber)
    eng_q.tick(t_r3)
    t_r4 = t_r3 + eng_q.AMBER_DURATION_S + 0.1
    eng_q.tick(t_r4)  # -> PREEMPT_ALL_RED
    t_r5 = t_r4 + eng_q.ALL_RED_DURATION_S + 0.1
    eng_q.tick(t_r5)  # -> PREEMPT_GREEN for promoted AMB-102
    # Regression check: promotion must hold green across a ticker pass with no
    # new beacon (previously reverted instantly on a stale last_beacon_at).
    eng_q.tick(t_r5 + 0.4)
    assert eng_q.junctions["JUNC-01"].phase_state == "PREEMPT_GREEN"
    assert eng_q.junctions["JUNC-01"].preempted_by == "AMB-102"
    step("fcfs_queue_promotion", make_packet(eng_q, "AMB-102", 11.01680, 76.95510, 90.0, 32.0, 2), "PREEMPT_AUTHORIZED", engine=eng_q, now=t_r5 + 0.5)

    # 12. Manual-override hold blocks preemption; resume releases the hold for normal operation.
    eng_m = PreemptionEngine()
    eng_m.force_normal("JUNC-01")  # hold: manual_override = True
    held_by_operator, _ = eng_m.process_beacon(make_packet(eng_m, "AMB-108", 11.01602, 76.95580, 0.0, 34.0, 1))
    assert held_by_operator["reason"] == "MANUAL_OVERRIDE_ACTIVE"
    eng_m.resume_normal("JUNC-01")  # release: manual_override = False
    step("manual_override_hold_release", make_packet(eng_m, "AMB-108", 11.01602, 76.95580, 0.0, 34.0, 2), "PREEMPT_AUTHORIZED", engine=eng_m)

    # Measure multi-trial latency over 1,000 beacons
    eng2 = PreemptionEngine()
    t_start = time.perf_counter()
    for i in range(1, 1001):
        eng2.process_beacon(make_packet(eng2, "AMB-108", 11.01610, 76.95580, 0.0, 35.0, i))
    total_ms = (time.perf_counter() - t_start) * 1000.0
    avg_ms = total_ms / 1000.0

    # Safe state-machine timing verification
    j = eng2.junctions["JUNC-01"]
    assert j.phase_state == "PREEMPT_AMBER"
    eng2.tick(j.phase_changed_at + eng2.AMBER_DURATION_S + 0.05)
    assert j.phase_state == "PREEMPT_ALL_RED"
    eng2.tick(j.phase_changed_at + eng2.ALL_RED_DURATION_S + 0.05)
    assert j.phase_state == "PREEMPT_GREEN"
    assert j.lights == {"N": "R", "E": "R", "S": "G", "W": "R"}

    summary = {
        "total_scenarios": len(outcomes),
        "passed_scenarios": sum(1 for o in outcomes if o["passed"]),
        "avg_beacon_processing_ms": round(avg_ms, 4),
        "throughput_beacons_per_sec": round(1000.0 / (total_ms / 1000.0), 1),
        "estimated_wait_without_preemption_s": 43.0,  # Typical 90s Indian 4-way cycle average wait + queue clearance
        "estimated_wait_with_lifelane_s": 5.0,      # 3s amber + 2s all-red clearance on real road
        "estimated_delay_saved_per_junction_s": 38.0,
        "safe_transition_sequence": ["PREEMPT_AMBER", "PREEMPT_ALL_RED", "PREEMPT_GREEN"],
        "outcomes": outcomes,
    }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", default=str(ROOT / "simulator" / "benchmark_results.json"))
    args = parser.parse_args()

    summary = run_benchmark()
    Path(args.save).write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("=== LifeLane Benchmark ===")
    for o in summary["outcomes"]:
        mark = "PASS" if o["passed"] else "FAIL"
        print(f"  [{mark}] {o['scenario']:<28} -> {o['actual']:<22} ({o['processing_ms']} ms)")
    print(f"\nScenarios Passed: {summary['passed_scenarios']}/{summary['total_scenarios']}")
    print(f"Avg Backend Processing (1000 beacons): {summary['avg_beacon_processing_ms']} ms ({summary['throughput_beacons_per_sec']} beacons/sec)")
    print(f"Saved: {args.save}")

    if summary["passed_scenarios"] != summary["total_scenarios"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
