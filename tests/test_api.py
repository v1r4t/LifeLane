"""FastAPI integration tests for LifeLane monitoring backend."""
from __future__ import annotations

import asyncio
import sys
import tempfile
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import main  # noqa: E402
from db import AuditStore  # noqa: E402
from engine import sign_beacon  # noqa: E402

ADMIN_HEADERS = {"X-Admin-Token": getattr(main, "ADMIN_TOKEN", "lifelane-demo-token")}


def _next_test_nonce() -> int:
    """Stay above persisted/monotonic nonces so ASGI tests never trip replay."""
    floor = max([100, main._nonce_counter] + list(main.engine.last_nonce.values()))
    main._nonce_counter = floor + 1
    return main._nonce_counter


def test_api_health_state_and_override():
    async def _run():
        main._reset_scenario_state()
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/api/health")
            assert r.status_code == 200
            assert r.json()["status"] == "ok"

            st = await client.get("/api/state")
            assert st.status_code == 200
            assert len(st.json()["junctions"]) >= 2

            # Send valid signed beacon
            secret = main.engine.ambulances["AMB-108"]["secret"]
            ts = int(time.time())
            nonce = _next_test_nonce()
            sig = sign_beacon(secret, "AMB-108", 11.01610, 76.95580, 0.0, 35.0, ts, nonce, True)
            b = await client.post(
                "/api/beacon",
                json={
                    "amb_id": "AMB-108",
                    "lat": 11.01610,
                    "lon": 76.95580,
                    "heading": 0.0,
                    "speed_kmh": 35.0,
                    "ts": ts,
                    "nonce": nonce,
                    "emergency": True,
                    "sig": sig,
                },
            )
            assert b.status_code == 200
            assert b.json()["reason"] == "PREEMPT_AUTHORIZED"

            # Operator override works (admin token required)
            ov = await client.post(
                "/api/junctions/JUNC-01/force-normal", headers=ADMIN_HEADERS
            )
            assert ov.status_code == 200

            # Ambulance revoke toggle works
            rev = await client.patch(
                "/api/ambulances/AMB-108", json={"revoked": True}, headers=ADMIN_HEADERS
            )
            assert rev.status_code == 200
            assert rev.json()["revoked"] is True
            await client.patch(
                "/api/ambulances/AMB-108", json={"revoked": False}, headers=ADMIN_HEADERS
            )

            # Release the override so later tests see a clean junction.
            res = await client.post("/api/junctions/JUNC-01/resume", headers=ADMIN_HEADERS)
            assert res.status_code == 200

            # Audit CSV export works
            csv_res = await client.get("/api/audit/export.csv")
            assert csv_res.status_code == 200
            assert "event_type" in csv_res.text

    asyncio.run(_run())


def test_admin_auth_enforced_on_control_routes():
    async def _run():
        main._reset_scenario_state()
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Open routes stay open without a token.
            for path in ("/api/health", "/api/state", "/api/audit", "/api/policy"):
                assert (await client.get(path)).status_code == 200, path

            # /api/beacon is open too (bad signature still yields an HTTP 200).
            bad_beacon = await client.post(
                "/api/beacon",
                json={
                    "amb_id": "AMB-108", "lat": 11.01610, "lon": 76.95580,
                    "heading": 0.0, "speed_kmh": 35.0, "ts": int(time.time()),
                    "nonce": _next_test_nonce(), "emergency": True, "sig": "bad",
                },
            )
            assert bad_beacon.status_code == 200
            assert bad_beacon.json()["reason"] == "INVALID_HMAC"

            protected = [
                ("PATCH", "/api/ambulances/AMB-108", {"json": {"active_dispatch": True}}),
                ("POST", "/api/junctions/JUNC-01/force-normal", {}),
                ("POST", "/api/junctions/JUNC-01/resume", {}),
                ("POST", "/api/simulate", {"json": {"scenario": "spoof"}}),
            ]
            for method, path, kwargs in protected:
                missing = await client.request(method, path, **kwargs)
                assert missing.status_code == 401, (method, path, missing.status_code)
                wrong = await client.request(
                    method, path, headers={"X-Admin-Token": "not-the-token"}, **kwargs
                )
                assert wrong.status_code == 403, (method, path, wrong.status_code)

            good = await client.patch(
                "/api/ambulances/AMB-108", headers=ADMIN_HEADERS, json={"active_dispatch": True}
            )
            assert good.status_code == 200

    asyncio.run(_run())


def test_policy_endpoint_reflects_control_state():
    async def _run():
        main._reset_scenario_state()
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            body = (await client.get("/api/policy")).json()
            assert set(body) == {"ts", "devices", "junctions"}
            assert isinstance(body["ts"], (int, float))
            assert all(
                set(v) == {"active_dispatch", "revoked"} for v in body["devices"].values()
            )
            assert all(set(v) == {"manual_override"} for v in body["junctions"].values())
            assert body["devices"]["AMB-108"]["active_dispatch"] is True
            assert body["devices"]["AMB-108"]["revoked"] is False
            assert body["junctions"]["JUNC-01"]["manual_override"] is False

            await client.patch(
                "/api/ambulances/AMB-108",
                headers=ADMIN_HEADERS,
                json={"active_dispatch": False, "revoked": True},
            )
            changed = (await client.get("/api/policy")).json()
            assert changed["devices"]["AMB-108"] == {
                "active_dispatch": False, "revoked": True
            }

            await client.post(
                "/api/junctions/JUNC-01/force-normal", headers=ADMIN_HEADERS
            )
            held = (await client.get("/api/policy")).json()
            assert held["junctions"]["JUNC-01"]["manual_override"] is True

            await client.post("/api/junctions/JUNC-01/resume", headers=ADMIN_HEADERS)
            released = (await client.get("/api/policy")).json()
            assert released["junctions"]["JUNC-01"]["manual_override"] is False
        main._reset_scenario_state()

    asyncio.run(_run())


def test_scenario_reset_and_heading_away_scenario():
    async def _run():
        main._reset_scenario_state()
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Dirty state must be cleaned by the reset helper; nonces must not be.
            main.engine.ambulances["AMB-108"]["revoked"] = True
            main.engine.junctions["JUNC-01"].manual_override = True
            nonce_before = main.engine.last_nonce.get("AMB-108", 0)
            counter_before = main._nonce_counter
            main._reset_scenario_state()
            assert main.engine.ambulances["AMB-108"]["revoked"] is False
            assert main.engine.junctions["JUNC-01"].manual_override is False
            assert main.engine.last_nonce.get("AMB-108", 0) == nonce_before
            assert main._nonce_counter == counter_before

            resp = await client.post(
                "/api/simulate", headers=ADMIN_HEADERS, json={"scenario": "heading_away"}
            )
            assert resp.status_code == 200
            assert resp.json() == {"ok": True, "started": "heading_away"}
            if main._sim_task:
                await asyncio.wait_for(main._sim_task, timeout=2.0)

            events = (await client.get("/api/audit?limit=10")).json()["events"]
            assert any(e["event_type"] == "HEADING_AWAY_IGNORED" for e in events)
            policy = (await client.get("/api/policy")).json()
            assert policy["devices"]["AMB-108"]["active_dispatch"] is True

    asyncio.run(_run())


def test_audit_state_persistence():
    with tempfile.TemporaryDirectory() as tmp:
        store = AuditStore(Path(tmp) / "state-test.db")
        assert store.get_state("nonce:AMB-108") is None
        store.set_state("nonce:AMB-108", "42")
        assert store.get_state("nonce:AMB-108") == "42"
        store.set_state("nonce:AMB-108", "43")
        assert store.get_state("nonce:AMB-108") == "43"


def test_audit_hash_chain_detects_tampering():
    async def _run():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            result = (await client.get("/api/audit/verify")).json()
            assert result["ok"] is True
            assert result["checked"] == result["total"]
            event = (await client.get("/api/audit?limit=1")).json()["events"][0]
            assert event["row_hash"] and event["prev_hash"] is not None

    asyncio.run(_run())

    import sqlite3

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "chain-test.db"
        store = AuditStore(path)
        store.log("TYPE_A", "INFO", "first")
        store.log("TYPE_B", "HIGH", "second")
        assert store.verify_chain()["ok"] is True
        assert store.get_state("audit_count") == "2"
        assert store.get_state("audit_head")
        conn = sqlite3.connect(path)
        try:
            conn.execute("UPDATE audit_events SET message = 'tampered' WHERE id = 1")
            conn.commit()
        finally:
            conn.close()
        assert store.verify_chain()["ok"] is False

    # Truncating the tail must also be detected via the stored anchor.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "truncate-test.db"
        store = AuditStore(path)
        store.log("TYPE_A", "INFO", "first")
        store.log("TYPE_B", "HIGH", "second")
        store.log("TYPE_C", "INFO", "third")
        assert store.verify_chain()["ok"] is True
        conn = sqlite3.connect(path)
        try:
            conn.execute("DELETE FROM audit_events WHERE id = 3")
            conn.commit()
        finally:
            conn.close()
        result = store.verify_chain()
        assert result["ok"] is False
        assert result["detail"] == "truncated_or_cleared"
