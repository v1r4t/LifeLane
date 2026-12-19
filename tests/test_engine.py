"""Unit tests for LifeLane geometry, HMAC security, anti-misuse & state machine."""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from engine import (  # noqa: E402
    PreemptionEngine,
    haversine_meters,
    heading_to_approach_lane,
    sign_beacon,
    verify_beacon_signature,
)


def _signed(eng: PreemptionEngine, amb_id: str, lat: float, lon: float, heading: float, speed: float, nonce: int, emergency: bool = True) -> dict:
    ts = int(time.time())
    sig = sign_beacon(eng.ambulances[amb_id]["secret"], amb_id, lat, lon, heading, speed, ts, nonce, emergency)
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


def test_haversine_and_heading():
    d = haversine_meters(11.01680, 76.95580, 11.01602, 76.95580)
    assert 80.0 < d < 95.0
    assert heading_to_approach_lane(0.0) == "S"
    assert heading_to_approach_lane(90.0) == "W"
    assert heading_to_approach_lane(180.0) == "N"
    assert heading_to_approach_lane(270.0) == "E"


def test_hmac_sign_and_tamper():
    sig = sign_beacon("secret", "AMB-108", 11.016, 76.955, 0.0, 30.0, 1000, 1, True)
    assert verify_beacon_signature("secret", sig, "AMB-108", 11.016, 76.955, 0.0, 30.0, 1000, 1, True)
    assert not verify_beacon_signature("wrong", sig, "AMB-108", 11.016, 76.955, 0.0, 30.0, 1000, 1, True)


def test_safe_phase_transition_sequence():
    eng = PreemptionEngine()
    now = 1000.0
    eng.junctions["JUNC-01"].active_lane = "N"
    eng.junctions["JUNC-01"].phase_state = "NORMAL_GREEN"

    res, alerts = eng.process_beacon(_signed(eng, "AMB-108", 11.01602, 76.95580, 0.0, 34.0, 1), now=now)
    assert res["reason"] == "PREEMPT_AUTHORIZED"
    assert res["lane"] == "S"
    assert any(a["event_type"] == "PREEMPT_TRIGGERED" for a in alerts)

    j = eng.junctions["JUNC-01"]
    assert j.phase_state == "PREEMPT_AMBER"
    assert j.lights["N"] == "Y" and j.lights["S"] == "R"

    eng.tick(now + eng.AMBER_DURATION_S + 0.05)
    assert j.phase_state == "PREEMPT_ALL_RED"
    assert all(c == "R" for c in j.lights.values())

    eng.tick(now + eng.AMBER_DURATION_S + eng.ALL_RED_DURATION_S + 0.1)
    assert j.phase_state == "PREEMPT_GREEN"
    assert j.lights == {"N": "R", "E": "R", "S": "G", "W": "R"}

    # Auto-revert after beacon stops arriving
    eng.tick(now + eng.HOLD_TIMEOUT_S + 1.0)
    assert j.phase_state == "NORMAL_AMBER"
    assert j.preempted_by is None


def test_anti_misuse_gates():
    eng = PreemptionEngine()
    # Replay
    p = _signed(eng, "AMB-108", 11.01610, 76.95580, 0.0, 32.0, 10)
    eng.process_beacon(p)
    res_rep, _ = eng.process_beacon(p)
    assert res_rep["reason"] == "REPLAY_NONCE"

    # Stationary misuse
    eng.force_normal("JUNC-01")
    res_stat, alerts = eng.process_beacon(_signed(eng, "AMB-108", 11.01620, 76.95580, 0.0, 0.5, 11))
    assert res_stat["reason"] == "STATIONARY_TRIGGER"
    assert alerts[0]["event_type"] == "STATIONARY_MISUSE"

    # No active dispatch
    res_disp, alerts = eng.process_beacon(_signed(eng, "AMB-999", 11.01620, 76.95580, 0.0, 34.0, 1))
    assert res_disp["reason"] == "NO_ACTIVE_DISPATCH"
    assert alerts[0]["event_type"] == "NO_ACTIVE_DISPATCH"

    # Revoked token
    eng.ambulances["AMB-108"]["revoked"] = True
    res_rev, _ = eng.process_beacon(_signed(eng, "AMB-108", 11.01620, 76.95580, 0.0, 34.0, 12))
    assert res_rev["reason"] == "DEVICE_REVOKED"


def test_moving_away_and_multi_ambulance():
    eng = PreemptionEngine()
    # Passed junction heading North
    res_away, _ = eng.process_beacon(_signed(eng, "AMB-108", 11.01730, 76.95580, 0.0, 35.0, 1))
    assert res_away["reason"] == "MOVING_AWAY"

    # Legitimate preemption by AMB-108 then conflict by AMB-102
    r1, _ = eng.process_beacon(_signed(eng, "AMB-108", 11.01610, 76.95580, 0.0, 35.0, 2))
    r2, a2 = eng.process_beacon(_signed(eng, "AMB-102", 11.01680, 76.95510, 90.0, 32.0, 1))
    assert r1["reason"] == "PREEMPT_AUTHORIZED"
    assert r2["reason"] == "QUEUED_BEHIND_ACTIVE"
    assert any(a["event_type"] == "MULTI_AMBULANCE_QUEUED" for a in a2)
