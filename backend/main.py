"""LifeLane FastAPI Backend + WebSockets + Anti-Misuse Monitoring API."""
from __future__ import annotations

import asyncio
import csv
import hmac
import io
import os
import time
from contextlib import asynccontextmanager
from typing import List, Optional, Set

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

# Support both `uvicorn backend.main:app` from the repo root and
# `cd backend; uvicorn main:app` (the README documents both).
try:
    from .db import AuditStore
    from .engine import DEFAULT_AMBULANCES, PreemptionEngine, sign_beacon
except ImportError:  # executed as a top-level module
    from db import AuditStore
    from engine import DEFAULT_AMBULANCES, PreemptionEngine, sign_beacon

ADMIN_TOKEN = os.environ.get("LIFELANE_ADMIN_TOKEN", "lifelane-demo-token")
CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "LIFELANE_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]

audit = AuditStore()


def _persist_nonce(amb_id: str, nonce: int) -> None:
    """Persist the highest accepted nonce so replay protection survives restarts."""
    audit.set_state(f"nonce:{amb_id}", str(nonce))


engine = PreemptionEngine(persist_nonce=_persist_nonce)
# Restore replay protection at boot (the signal firmware polls /api/policy too).
for _amb_id in engine.ambulances:
    _saved_nonce = audit.get_state(f"nonce:{_amb_id}")
    if _saved_nonce is not None:
        try:
            engine.last_nonce[_amb_id] = int(_saved_nonce)
        except ValueError:
            pass

ws_clients: Set[WebSocket] = set()
_sim_task: Optional[asyncio.Task] = None
# Keep simulator-generated nonces above any value restored from persistence.
_nonce_counter = max([100] + list(engine.last_nonce.values()))


def _require_admin(
    x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
) -> None:
    if x_admin_token is None:
        raise HTTPException(status_code=401, detail="Admin token required")
    if not hmac.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=403, detail="Invalid admin token")


class BeaconPayload(BaseModel):
    amb_id: str
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    heading: float = Field(ge=0.0, lt=360.0)
    speed_kmh: float = Field(ge=0.0, le=200.0)
    ts: int
    nonce: int
    emergency: bool = True
    sig: str


class AmbulanceUpdate(BaseModel):
    active_dispatch: Optional[bool] = None
    revoked: Optional[bool] = None


class ScenarioRequest(BaseModel):
    scenario: str  # normal, spoof, stationary, no_dispatch, replay, multi_ambulance, heading_away


async def broadcast(payload: dict) -> None:
    dead: List[WebSocket] = []
    for ws in list(ws_clients):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        ws_clients.discard(ws)


async def _phase_ticker() -> None:
    while True:
        await asyncio.sleep(0.4)
        events = engine.tick()
        # Persist first, then broadcast the LOGGED dicts (with their "id") so the
        # dashboard's id-based dedup cannot drop PREEMPT_GREEN_ACTIVE / PREEMPT_REVERT.
        logged = [audit.log(**ev) for ev in events]
        if ws_clients:
            await broadcast({"type": "state", "data": engine.snapshot(), "events": logged})


@asynccontextmanager
async def lifespan(app: FastAPI):
    audit.log("SYSTEM_BOOT", "INFO", "LifeLane monitoring backend started (2 junctions, 3 fleet units).")
    task = asyncio.create_task(_phase_ticker())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="LifeLane API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-Admin-Token"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "ts": time.time(), "junctions": len(engine.junctions)}


@app.get("/api/state")
def get_state():
    return engine.snapshot()


@app.get("/api/policy")
def get_policy():
    """Device/junction policy for the signal ESP32 (no auth, polled at boot)."""
    return {
        "ts": time.time(),
        "devices": {
            amb_id: {
                "active_dispatch": bool(a.get("active_dispatch")),
                "revoked": bool(a.get("revoked")),
            }
            for amb_id, a in engine.ambulances.items()
        },
        "junctions": {
            junction_id: {"manual_override": bool(j.manual_override)}
            for junction_id, j in engine.junctions.items()
        },
    }


@app.get("/api/audit")
def get_audit(limit: int = 80):
    return {"events": audit.recent(limit)}


@app.get("/api/audit/verify")
def verify_audit_chain():
    """Verify the hash chain; any edited/deleted row produces ok=false."""
    return audit.verify_chain()


@app.get("/api/audit/export.csv")
def export_audit_csv():
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf, fieldnames=[
            "id", "ts", "event_type", "severity", "amb_id", "junction_id", "message",
            "prev_hash", "row_hash",
        ]
    )
    writer.writeheader()
    for row in reversed(audit.recent(500)):
        writer.writerow(row)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=lifelane_audit_log.csv"},
    )


@app.post("/api/beacon")
async def ingest_beacon(payload: BeaconPayload):
    t0 = time.perf_counter()
    result, alerts = engine.process_beacon(payload.model_dump())
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    logged = [audit.log(**a) for a in alerts]
    result["processing_ms"] = latency_ms
    await broadcast({"type": "state", "data": engine.snapshot(), "events": logged})
    return result


@app.patch("/api/ambulances/{amb_id}", dependencies=[Depends(_require_admin)])
async def update_ambulance(amb_id: str, body: AmbulanceUpdate):
    amb = engine.ambulances.get(amb_id)
    if not amb:
        raise HTTPException(status_code=404, detail="Ambulance not found")
    changes = []
    if body.active_dispatch is not None:
        amb["active_dispatch"] = body.active_dispatch
        changes.append(f"active_dispatch={body.active_dispatch}")
    if body.revoked is not None:
        amb["revoked"] = body.revoked
        changes.append(f"revoked={body.revoked}")
    ev = audit.log(
        "OPERATOR_ACTION",
        "HIGH" if body.revoked else "INFO",
        f"Control team updated {amb_id}: {', '.join(changes)}.",
        amb_id=amb_id,
    )
    await broadcast({"type": "state", "data": engine.snapshot(), "events": [ev]})
    return {"ok": True, "amb_id": amb_id, "active_dispatch": amb["active_dispatch"], "revoked": amb["revoked"]}


@app.post("/api/junctions/{junction_id}/force-normal", dependencies=[Depends(_require_admin)])
async def force_normal(junction_id: str):
    if not engine.force_normal(junction_id):
        raise HTTPException(status_code=404, detail="Junction not found")
    ev = audit.log(
        "OPERATOR_OVERRIDE",
        "HIGH",
        f"Control team forced {junction_id} back to normal signal cycle.",
        junction_id=junction_id,
    )
    await broadcast({"type": "state", "data": engine.snapshot(), "events": [ev]})
    return {"ok": True, "junction_id": junction_id}


@app.post("/api/junctions/{junction_id}/resume", dependencies=[Depends(_require_admin)])
async def resume_normal(junction_id: str):
    if not engine.resume_normal(junction_id):
        raise HTTPException(status_code=404, detail="Junction not found")
    ev = audit.log(
        "OPERATOR_RESUME",
        "INFO",
        f"Control team released manual hold and resumed normal cycle at {junction_id}.",
        junction_id=junction_id,
    )
    await broadcast({"type": "state", "data": engine.snapshot(), "events": [ev]})
    return {"ok": True, "junction_id": junction_id}


def _next_nonce() -> int:
    global _nonce_counter
    _nonce_counter += 1
    return _nonce_counter


def _make_signed(amb_id: str, lat: float, lon: float, heading: float, speed: float, emergency: bool = True, nonce: Optional[int] = None, tamper_sig: bool = False) -> dict:
    secret = engine.ambulances[amb_id]["secret"]
    # Firmware signs ts from millis()/1000 uptime, not epoch; the backend never
    # freshness-checks it (nonce handles replay), so this demo value is fine.
    ts = int(time.time())
    n = nonce if nonce is not None else _next_nonce()
    sig = sign_beacon(secret, amb_id, lat, lon, heading, speed, ts, n, emergency)
    if tamper_sig:
        sig = "0000deadbeef0000"
    return {
        "amb_id": amb_id,
        "lat": lat,
        "lon": lon,
        "heading": heading,
        "speed_kmh": speed,
        "ts": ts,
        "nonce": n,
        "emergency": emergency,
        "sig": sig,
    }


def _reset_scenario_state() -> None:
    """Restore demo defaults so one scenario cannot leak state into the next."""
    defaults = {a["amb_id"]: a for a in DEFAULT_AMBULANCES}
    for amb_id, amb in engine.ambulances.items():
        baseline = defaults.get(amb_id)
        if baseline:
            amb["active_dispatch"] = baseline["active_dispatch"]
            amb["revoked"] = baseline["revoked"]
    for j in engine.junctions.values():
        j.phase_state = "NORMAL_GREEN"
        j.active_lane = "N"
        j.pending_lane = None
        j.lights = {"N": "G", "E": "R", "S": "R", "W": "R"}
        j.preempted_by = None
        j.last_beacon_at = 0.0
        j.manual_override = False  # clean normal state, never a manual hold
        j.phase_changed_at = time.time()
        j.queue.clear()
    engine.trigger_times.clear()
    # Deliberately NOT resetting _nonce_counter or last_nonce: replay protection
    # must stay monotonic across scenarios and backend restarts.


async def _run_scenario_task(scenario: str) -> None:
    _reset_scenario_state()
    if scenario == "normal":
        # AMB-108 approaches JUNC-01 (11.01680, 76.95580) from South heading North (0 deg)
        engine.ambulances["AMB-108"]["active_dispatch"] = True
        engine.ambulances["AMB-108"]["revoked"] = False
        track = [
            (11.01510, 76.95580, 0.0, 38.0),
            (11.01560, 76.95580, 0.0, 36.0),
            (11.01602, 76.95580, 0.0, 34.0),  # ~87m -> inside 100m geofence
            (11.01630, 76.95580, 0.0, 31.0),  # ~56m
            (11.01658, 76.95580, 0.0, 28.0),  # ~25m
            (11.01682, 76.95580, 0.0, 29.0),  # passing junction
            (11.01725, 76.95580, 0.0, 35.0),  # moving away
            (11.01790, 76.95580, 0.0, 40.0),  # cleared
        ]
        for lat, lon, hdg, spd in track:
            pkt = _make_signed("AMB-108", lat, lon, hdg, spd, True)
            _, alerts = engine.process_beacon(pkt)
            logged = [audit.log(**a) for a in alerts]
            await broadcast({"type": "state", "data": engine.snapshot(), "events": logged})
            await asyncio.sleep(1.0)

    elif scenario == "spoof":
        pkt = _make_signed("AMB-108", 11.01610, 76.95580, 0.0, 35.0, True, tamper_sig=True)
        _, alerts = engine.process_beacon(pkt)
        logged = [audit.log(**a) for a in alerts]
        await broadcast({"type": "state", "data": engine.snapshot(), "events": logged})

    elif scenario == "stationary":
        engine.ambulances["AMB-108"]["active_dispatch"] = True
        engine.ambulances["AMB-108"]["revoked"] = False
        pkt = _make_signed("AMB-108", 11.01625, 76.95580, 0.0, 0.5, True)
        _, alerts = engine.process_beacon(pkt)
        logged = [audit.log(**a) for a in alerts]
        await broadcast({"type": "state", "data": engine.snapshot(), "events": logged})

    elif scenario == "no_dispatch":
        engine.ambulances["AMB-999"]["active_dispatch"] = False
        engine.ambulances["AMB-999"]["revoked"] = False
        pkt = _make_signed("AMB-999", 11.01620, 76.95580, 0.0, 34.0, True)
        _, alerts = engine.process_beacon(pkt)
        logged = [audit.log(**a) for a in alerts]
        await broadcast({"type": "state", "data": engine.snapshot(), "events": logged})

    elif scenario == "replay":
        fixed_nonce = _next_nonce()
        pkt1 = _make_signed("AMB-108", 11.01550, 76.95580, 0.0, 35.0, True, nonce=fixed_nonce)
        engine.process_beacon(pkt1)
        _, alerts = engine.process_beacon(pkt1)  # replay identical signed packet
        logged = [audit.log(**a) for a in alerts]
        await broadcast({"type": "state", "data": engine.snapshot(), "events": logged})

    elif scenario == "multi_ambulance":
        engine.ambulances["AMB-108"]["active_dispatch"] = True
        engine.ambulances["AMB-102"]["active_dispatch"] = True
        pkt1 = _make_signed("AMB-108", 11.01610, 76.95580, 0.0, 35.0, True)
        pkt2 = _make_signed("AMB-102", 11.01680, 76.95510, 90.0, 32.0, True)
        _, a1 = engine.process_beacon(pkt1)
        _, a2 = engine.process_beacon(pkt2)
        logged = [audit.log(**a) for a in (a1 + a2)]
        await broadcast({"type": "state", "data": engine.snapshot(), "events": logged})

    elif scenario == "heading_away":
        # North of JUNC-01 (~56 m) and still heading North: moving away, so the
        # backend and the ESP32 edge both emit MOVING_AWAY / HEADING_AWAY_IGNORED.
        pkt = _make_signed("AMB-108", 11.01730, 76.95580, 0.0, 35.0, True)
        _, alerts = engine.process_beacon(pkt)
        logged = [audit.log(**a) for a in alerts]
        await broadcast({"type": "state", "data": engine.snapshot(), "events": logged})


@app.post("/api/simulate", dependencies=[Depends(_require_admin)])
async def run_scenario(body: ScenarioRequest):
    global _sim_task
    valid = {
        "normal", "spoof", "stationary", "no_dispatch", "replay",
        "multi_ambulance", "heading_away",
    }
    if body.scenario not in valid:
        raise HTTPException(status_code=400, detail=f"Scenario must be one of {sorted(valid)}")
    if _sim_task and not _sim_task.done():
        _sim_task.cancel()
    _sim_task = asyncio.create_task(_run_scenario_task(body.scenario))
    return {"ok": True, "started": body.scenario}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    ws_clients.add(ws)
    await ws.send_json({"type": "state", "data": engine.snapshot(), "events": audit.recent(20)})
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_clients.discard(ws)
