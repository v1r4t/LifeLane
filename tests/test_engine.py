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


def test_heading_tolerance_rejection():
    assert PreemptionEngine.HEADING_TOL_DEG == 30.0
    assert heading_to_approach_lane(29.0) == "S"
    assert heading_to_approach_lane(181.0) == "N"
    # Anything more than 30 deg off a cardinal must be rejected, not snapped.
    assert heading_to_approach_lane(31.0) is None
    assert heading_to_approach_lane(45.0) is None  # accepted under the old 45 deg tolerance
    assert heading_to_approach_lane(135.0) is None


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


def test_fcfs_queue_promotion_after_holder_revert():
    eng = PreemptionEngine()
    now = 1000.0
    j = eng.junctions["JUNC-01"]

    r1, _ = eng.process_beacon(_signed(eng, "AMB-108", 11.01610, 76.95580, 0.0, 35.0, 1), now=now)
    assert r1["reason"] == "PREEMPT_AUTHORIZED"

    # A queued unit beaconing repeatedly must not create duplicate FCFS entries.
    _, first_alerts = eng.process_beacon(
        _signed(eng, "AMB-102", 11.01680, 76.95510, 90.0, 32.0, 1), now=now
    )
    assert any(a["event_type"] == "MULTI_AMBULANCE_QUEUED" for a in first_alerts)
    r2, _ = eng.process_beacon(
        _signed(eng, "AMB-102", 11.01680, 76.95510, 90.0, 32.0, 2), now=now
    )
    assert r2["reason"] == "QUEUED_BEHIND_ACTIVE"
    assert len(j.queue) == 1
    assert set(j.queue[0]) == {"amb_id", "lane", "queued_at"}
    assert j.queue[0]["amb_id"] == "AMB-102"
    assert j.queue[0]["lane"] == "W"
    assert j.queue[0]["queued_at"] == now

    # Reach PREEMPT_GREEN (one phase per tick), then let the holder's link lapse.
    eng.tick(now + eng.AMBER_DURATION_S + 0.05)
    assert j.phase_state == "PREEMPT_ALL_RED"
    eng.tick(now + eng.AMBER_DURATION_S + eng.ALL_RED_DURATION_S + 0.1)
    assert j.phase_state == "PREEMPT_GREEN"

    t_end = now + eng.HOLD_TIMEOUT_S + 1.0
    events = eng.tick(t_end)
    assert any(e["event_type"] == "PREEMPT_REVERT" for e in events)
    promoted = [e for e in events if e["event_type"] == "QUEUE_PROMOTED"]
    assert len(promoted) == 1
    assert promoted[0]["amb_id"] == "AMB-102"
    assert j.preempted_by == "AMB-102"
    assert j.pending_lane == "W"
    assert j.phase_state == "PREEMPT_AMBER"
    assert j.queue == []
    # Amber clearance first: never an instant green or conflicting greens.
    assert j.lights == {"N": "R", "E": "R", "S": "Y", "W": "R"}
    assert sum(1 for c in j.lights.values() if c == "G") == 0

    eng.tick(t_end + eng.AMBER_DURATION_S + 0.05)
    assert j.phase_state == "PREEMPT_ALL_RED"
    eng.tick(t_end + eng.AMBER_DURATION_S + eng.ALL_RED_DURATION_S + 0.1)
    assert j.phase_state == "PREEMPT_GREEN"
    assert j.active_lane == "W"
    assert j.lights == {"N": "R", "E": "R", "S": "R", "W": "G"}

    # Promotion must hold green across a ticker pass with no new beacon
    # (regression: last_beacon_at was stale from the previous holder, so the
    # promoted unit instantly "link-lost" and reverted).
    eng.tick(t_end + eng.AMBER_DURATION_S + eng.ALL_RED_DURATION_S + 0.5)
    assert j.phase_state == "PREEMPT_GREEN"
    assert j.preempted_by == "AMB-102"


def test_manual_override_hold_and_release():
    eng = PreemptionEngine()
    j = eng.junctions["JUNC-01"]

    assert eng.force_normal("JUNC-01") is True
    assert j.manual_override is True
    assert j.phase_state == "NORMAL_AMBER"
    assert j.preempted_by is None and j.pending_lane is None and j.queue == []
    assert j.to_dict()["manual_override"] is True

    # The normal timed cycle keeps running under a manual hold.
    t0 = j.phase_changed_at
    eng.tick(t0 + eng.AMBER_DURATION_S + 0.05)
    assert j.phase_state == "NORMAL_ALL_RED"
    eng.tick(t0 + eng.AMBER_DURATION_S + eng.ALL_RED_DURATION_S + 0.1)
    assert j.phase_state == "NORMAL_GREEN"
    assert j.manual_override is True

    res, _ = eng.process_beacon(
        _signed(eng, "AMB-108", 11.01610, 76.95580, 0.0, 35.0, 1),
        now=t0 + eng.AMBER_DURATION_S + eng.ALL_RED_DURATION_S + 0.2,
    )
    assert res["reason"] == "MANUAL_OVERRIDE_ACTIVE"
    assert j.preempted_by is None

    assert eng.resume_normal("JUNC-01") is True
    assert j.manual_override is False
    assert j.phase_state == "NORMAL_GREEN"
    assert j.lights[j.active_lane] == "G"
    assert all(c == "R" for lane, c in j.lights.items() if lane != j.active_lane)


def test_heading_away_threshold_45_degrees():
    # ~56 m due south of JUNC-01 (bearing to junction ~= 0 deg).
    eng = PreemptionEngine()
    res, alerts = eng.process_beacon(
        _signed(eng, "AMB-108", 11.01630, 76.95580, 50.0, 35.0, 1), now=1000.0
    )
    assert res["reason"] == "MOVING_AWAY"
    assert any(a["event_type"] == "HEADING_AWAY_IGNORED" for a in alerts)

    # 44 deg is inside the 45 deg gate: it may fail lane tolerance, but it must
    # not be classified as moving away (the old 75 deg gate allowed 50 deg).
    eng2 = PreemptionEngine()
    res2, _ = eng2.process_beacon(
        _signed(eng2, "AMB-108", 11.01630, 76.95580, 44.0, 35.0, 1), now=1000.0
    )
    assert res2["reason"] != "MOVING_AWAY"


def test_nonce_persistence_callback():
    saved = []
    eng = PreemptionEngine(persist_nonce=lambda amb_id, nonce: saved.append((amb_id, nonce)))
    pkt = _signed(eng, "AMB-108", 11.01610, 76.95580, 0.0, 35.0, 7)
    eng.process_beacon(pkt, now=1000.0)
    assert saved == [("AMB-108", 7)]

    replay, _ = eng.process_beacon(pkt, now=1000.0)
    assert replay["reason"] == "REPLAY_NONCE"
    assert saved == [("AMB-108", 7)]  # rejected packets must not persist a nonce

    eng.process_beacon(_signed(eng, "AMB-108", 11.01610, 76.95580, 0.0, 35.0, 8), now=1000.0)
    assert saved[-1] == ("AMB-108", 8)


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


def test_secret_environment_override(monkeypatch):
    monkeypatch.setenv("LIFELANE_SECRET_AMB_108", "prod-secret-from-env")
    eng = PreemptionEngine()
    assert eng.ambulances["AMB-108"]["secret"] == "prod-secret-from-env"
    assert eng.ambulances["AMB-102"]["secret"] == "ll-dev-secret-amb-102-change-in-prod"


def test_rate_limit_blocks_burst_of_new_preemptions():
    eng = PreemptionEngine()
    for nonce in range(1, 10):
        eng.resume_normal("JUNC-01")  # clear holder so each beacon is a NEW trigger
        res, alerts = eng.process_beacon(
            _signed(eng, "AMB-108", 11.01602, 76.95580, 0.0, 34.0, nonce), now=1000.0 + nonce
        )
        if nonce <= 8:
            assert res["reason"] == "PREEMPT_AUTHORIZED", nonce
        else:
            assert res["reason"] == "RATE_LIMITED"
            assert any(a["event_type"] == "RATE_LIMITED" for a in alerts)
