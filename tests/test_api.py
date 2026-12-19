"""FastAPI integration tests for LifeLane monitoring backend."""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import main  # noqa: E402
from engine import sign_beacon  # noqa: E402


def test_api_health_state_and_override():
    async def _run():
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
            nonce = 9001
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

            # Operator override works
            ov = await client.post("/api/junctions/JUNC-01/force-normal")
            assert ov.status_code == 200

            # Ambulance revoke toggle works
            rev = await client.patch("/api/ambulances/AMB-108", json={"revoked": True})
            assert rev.status_code == 200
            assert rev.json()["revoked"] is True
            await client.patch("/api/ambulances/AMB-108", json={"revoked": False})

            # Audit CSV export works
            csv_res = await client.get("/api/audit/export.csv")
            assert csv_res.status_code == 200
            assert "event_type" in csv_res.text

    asyncio.run(_run())
