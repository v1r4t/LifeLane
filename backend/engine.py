"""LifeLane core geometry, HMAC security, and anti-misuse engine."""
from __future__ import annotations

import hashlib
import hmac
import math
import os
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

EARTH_RADIUS_M = 6_371_000.0
LANES = ("N", "E", "S", "W")

# Default Coimbatore/Amrita-area demo intersection (easily configurable)
DEFAULT_JUNCTIONS = [
    {
        "junction_id": "JUNC-01",
        "name": "Avinashi Rd × Race Course Junction",
        "lat": 11.01680,
        "lon": 76.95580,
        "geofence_m": 100.0,
    },
    {
        "junction_id": "JUNC-02",
        "name": "Gandhipuram Hospital Crossing",
        "lat": 11.01950,
        "lon": 76.95580,
        "geofence_m": 100.0,
    },
]

DEFAULT_AMBULANCES = [
    {
        "amb_id": "AMB-108",
        "callsign": "EMRI-108 Alpha",
        "hospital": "Coimbatore Medical College Hospital",
        "secret": "ll-dev-secret-amb-108-change-in-prod",
        "active_dispatch": True,
        "revoked": False,
    },
    {
        "amb_id": "AMB-102",
        "callsign": "Apollo ICU-2",
        "hospital": "Apollo Specialty Hospital",
        "secret": "ll-dev-secret-amb-102-change-in-prod",
        "active_dispatch": True,
        "revoked": False,
    },
    {
        "amb_id": "AMB-999",
        "callsign": "Unverified Test Unit",
        "hospital": "Demo Fleet",
        "secret": "ll-dev-secret-amb-999-change-in-prod",
        "active_dispatch": False,
        "revoked": False,
    },
]


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance between two WGS-84 points in meters."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return EARTH_RADIUS_M * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def angular_diff_deg(a: float, b: float) -> float:
    """Smallest angular separation between two compass bearings (0-180 deg)."""
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180.0 else d


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Forward compass bearing (0=N, 90=E, 180=S, 270=W) from point 1 to point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def heading_to_approach_lane(heading_deg: float, tolerance_deg: float = 30.0) -> Optional[str]:
    """Map travel heading to the junction approach lane the ambulance arrives on.

    Returns None when the closest cardinal target is more than ``tolerance_deg``
    away, so a diagonal/off-axis heading cannot silently claim a lane.
    """
    # Driving North (0 deg) => enters from South approach (S)
    mapping = {"S": 0.0, "W": 90.0, "N": 180.0, "E": 270.0}
    best_lane, best_diff = None, 999.0
    for lane, target in mapping.items():
        diff = angular_diff_deg(heading_deg, target)
        if diff < best_diff:
            best_lane, best_diff = lane, diff
    return best_lane if best_diff <= tolerance_deg else None


def canonical_beacon_string(
    amb_id: str,
    lat: float,
    lon: float,
    heading: float,
    speed_kmh: float,
    ts: int,
    nonce: int,
    emergency: bool,
) -> str:
    """Canonical payload format shared byte-for-byte with ESP32 firmware."""
    return (
        f"{amb_id}|{lat:.6f}|{lon:.6f}|{heading:.1f}|{speed_kmh:.1f}|"
        f"{ts}|{nonce}|{1 if emergency else 0}"
    )


def sign_beacon(
    secret: str,
    amb_id: str,
    lat: float,
    lon: float,
    heading: float,
    speed_kmh: float,
    ts: int,
    nonce: int,
    emergency: bool,
) -> str:
    """Compute truncated 16-hex HMAC-SHA256 matching firmware/ambulance."""
    msg = canonical_beacon_string(amb_id, lat, lon, heading, speed_kmh, ts, nonce, emergency)
    digest = hmac.new(secret.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()
    return digest[:16]


def verify_beacon_signature(
    secret: str,
    sig: str,
    amb_id: str,
    lat: float,
    lon: float,
    heading: float,
    speed_kmh: float,
    ts: int,
    nonce: int,
    emergency: bool,
) -> bool:
    expected = sign_beacon(secret, amb_id, lat, lon, heading, speed_kmh, ts, nonce, emergency)
    return hmac.compare_digest(expected.lower(), (sig or "").lower())


@dataclass
class JunctionState:
    junction_id: str
    name: str
    lat: float
    lon: float
    geofence_m: float = 100.0
    phase_state: str = "NORMAL_GREEN"  # NORMAL_GREEN, PREEMPT_AMBER, PREEMPT_ALL_RED, PREEMPT_GREEN
    active_lane: str = "N"
    pending_lane: Optional[str] = None
    lights: Dict[str, str] = field(default_factory=lambda: {"N": "G", "E": "R", "S": "R", "W": "R"})
    preempted_by: Optional[str] = None
    phase_changed_at: float = field(default_factory=time.time)
    last_beacon_at: float = 0.0
    manual_override: bool = False
    preemption_count: int = 0
    estimated_delay_saved_s: float = 0.0
    queue: List[dict] = field(default_factory=list)  # FCFS: {"amb_id", "lane", "queued_at"}

    def set_lights_for_lane(self, lane: str, color: str) -> None:
        self.lights = {l: (color if l == lane else "R") for l in LANES}

    def set_all_red(self) -> None:
        self.lights = {l: "R" for l in LANES}

    def to_dict(self) -> dict:
        return {
            "junction_id": self.junction_id,
            "name": self.name,
            "lat": self.lat,
            "lon": self.lon,
            "geofence_m": self.geofence_m,
            "phase_state": self.phase_state,
            "active_lane": self.active_lane,
            "pending_lane": self.pending_lane,
            "lights": dict(self.lights),
            "preempted_by": self.preempted_by,
            "manual_override": self.manual_override,
            "preemption_count": self.preemption_count,
            "estimated_delay_saved_s": round(self.estimated_delay_saved_s, 1),
            "queue": list(self.queue),
            "phase_age_s": round(max(0.0, time.time() - self.phase_changed_at), 1),
        }


class PreemptionEngine:
    """In-memory real-time state machine + anti-misuse rules (persists via callbacks)."""

    AMBER_DURATION_S = 1.2     # Accelerated for live demo (3.0 s on real road)
    ALL_RED_DURATION_S = 0.8   # Accelerated for live demo (2.0 s on real road)
    HOLD_TIMEOUT_S = 6.0
    MAX_PREEMPT_S = 45.0
    NORMAL_CYCLE_S = 10.0
    MIN_SPEED_KMH = 5.0
    HEADING_TOL_DEG = 30.0
    AVG_SIGNAL_WAIT_SAVED_S = 38.0  # Conservative estimate vs un-preempted red queue

    def __init__(
        self,
        junctions: Optional[List[dict]] = None,
        ambulances: Optional[List[dict]] = None,
        persist_nonce: Optional[Callable[[str, int], None]] = None,
    ):
        self.junctions: Dict[str, JunctionState] = {
            j["junction_id"]: JunctionState(**j) for j in (junctions or DEFAULT_JUNCTIONS)
        }
        # Dev defaults keep the PoC runnable; deployments override each secret
        # with LIFELANE_SECRET_<AMB_ID> (e.g. LIFELANE_SECRET_AMB_108).
        self.ambulances: Dict[str, dict] = {}
        for a in (ambulances or DEFAULT_AMBULANCES):
            unit = dict(a)
            env_name = "LIFELANE_SECRET_" + unit["amb_id"].replace("-", "_").upper()
            unit["secret"] = os.environ.get(env_name, unit.get("secret", ""))
            self.ambulances[unit["amb_id"]] = unit
        self.positions: Dict[str, dict] = {}
        self.last_nonce: Dict[str, int] = {}
        self.trigger_times: Dict[str, List[float]] = {}
        # Optional persistence hook: called whenever last_nonce[amb_id] advances.
        self.persist_nonce = persist_nonce

    def tick(self, now: Optional[float] = None) -> List[dict]:
        """Advance signal phase machines safely (Amber -> All-Red -> Green -> Revert)."""
        t = now if now is not None else time.time()
        events: List[dict] = []

        for j in self.junctions.values():
            elapsed = t - j.phase_changed_at

            # Manual override only blocks new preemptions (process_beacon); the
            # normal timed cycle keeps running so the junction stays safe/visible.

            if j.phase_state == "NORMAL_GREEN":
                j.set_lights_for_lane(j.active_lane, "G")
                if elapsed >= self.NORMAL_CYCLE_S:
                    j.phase_state = "NORMAL_AMBER"
                    j.phase_changed_at = t
                    j.set_lights_for_lane(j.active_lane, "Y")

            elif j.phase_state == "NORMAL_AMBER":
                j.set_lights_for_lane(j.active_lane, "Y")
                if elapsed >= self.AMBER_DURATION_S:
                    j.phase_state = "NORMAL_ALL_RED"
                    j.phase_changed_at = t
                    j.set_all_red()

            elif j.phase_state == "NORMAL_ALL_RED":
                j.set_all_red()
                if elapsed >= self.ALL_RED_DURATION_S:
                    idx = (LANES.index(j.active_lane) + 1) % len(LANES)
                    j.active_lane = LANES[idx]
                    j.phase_state = "NORMAL_GREEN"
                    j.phase_changed_at = t
                    j.set_lights_for_lane(j.active_lane, "G")

            elif j.phase_state == "PREEMPT_AMBER":
                j.set_lights_for_lane(j.active_lane, "Y")
                if elapsed >= self.AMBER_DURATION_S:
                    j.phase_state = "PREEMPT_ALL_RED"
                    j.phase_changed_at = t
                    j.set_all_red()

            elif j.phase_state == "PREEMPT_ALL_RED":
                j.set_all_red()
                if elapsed >= self.ALL_RED_DURATION_S:
                    j.active_lane = j.pending_lane or j.active_lane
                    j.pending_lane = None
                    j.phase_state = "PREEMPT_GREEN"
                    j.phase_changed_at = t
                    j.set_lights_for_lane(j.active_lane, "G")
                    events.append({
                        "event_type": "PREEMPT_GREEN_ACTIVE",
                        "severity": "INFO",
                        "amb_id": j.preempted_by,
                        "junction_id": j.junction_id,
                        "message": f"Safe transition complete: {j.active_lane} lane GREEN for {j.preempted_by}; all others RED.",
                    })

            elif j.phase_state == "PREEMPT_GREEN":
                j.set_lights_for_lane(j.active_lane, "G")
                link_lost = (t - j.last_beacon_at) > self.HOLD_TIMEOUT_S
                max_expired = elapsed >= self.MAX_PREEMPT_S
                if link_lost or max_expired:
                    old_amb = j.preempted_by
                    j.preempted_by = None
                    # Drop the holder from the FCFS queue (dedupe by amb_id).
                    j.queue = [q for q in j.queue if q["amb_id"] != old_amb]
                    events.append({
                        "event_type": "PREEMPT_REVERT",
                        "severity": "INFO",
                        "amb_id": old_amb,
                        "junction_id": j.junction_id,
                        "message": f"Returned {j.junction_id} to normal cycle ({'timeout' if max_expired else 'ambulance cleared'}).",
                    })

                    if j.queue:
                        # FCFS promotion: enter amber clearance, never snap to green.
                        nxt = j.queue.pop(0)
                        nxt_amb = nxt["amb_id"]
                        j.queue = [q for q in j.queue if q["amb_id"] != nxt_amb]
                        j.preempted_by = nxt_amb
                        # Grace period: without this, the promoted unit (whose last
                        # beacon may be old) would instantly "link-lose" and revert.
                        j.last_beacon_at = t
                        j.pending_lane = nxt["lane"]
                        j.phase_state = "PREEMPT_AMBER"
                        j.phase_changed_at = t
                        j.set_lights_for_lane(j.active_lane, "Y")
                        events.append({
                            "event_type": "QUEUE_PROMOTED",
                            "severity": "INFO",
                            "amb_id": nxt_amb,
                            "junction_id": j.junction_id,
                            "message": f"Promoted {nxt_amb} from FCFS queue at {j.junction_id}: "
                                       f"amber clearance before {nxt['lane']} lane GREEN.",
                        })
                    else:
                        j.phase_state = "NORMAL_AMBER"
                        j.phase_changed_at = t
                        j.set_lights_for_lane(j.active_lane, "Y")

        return events

    def process_beacon(self, beacon: dict, now: Optional[float] = None) -> Tuple[dict, List[dict]]:
        """Validate a signed ambulance beacon and evaluate preemption + anti-misuse."""
        t = now if now is not None else time.time()
        amb_id = str(beacon.get("amb_id", ""))
        lat = float(beacon.get("lat", 0.0))
        lon = float(beacon.get("lon", 0.0))
        heading = float(beacon.get("heading", 0.0)) % 360.0
        speed_kmh = float(beacon.get("speed_kmh", 0.0))
        # `ts` is a signed sequence correlate taken from the ESP32's millis()/1000
        # uptime clock, NOT an epoch timestamp. It is covered by the HMAC but is
        # deliberately not freshness-checked: an uptime value can legitimately be
        # far from wall-clock time (and can wrap/reset), so rejecting "old" ts
        # would drop valid beacons. Replay protection is the monotonic nonce below.
        ts = int(beacon.get("ts", 0))
        nonce = int(beacon.get("nonce", 0))
        emergency = bool(beacon.get("emergency", False))
        sig = str(beacon.get("sig", ""))

        alerts: List[dict] = []

        amb = self.ambulances.get(amb_id)
        if not amb:
            alert = {
                "event_type": "SPOOF_UNKNOWN_ID",
                "severity": "CRITICAL",
                "amb_id": amb_id,
                "junction_id": None,
                "message": f"Blocked beacon from unregistered ambulance ID '{amb_id}'.",
            }
            return {"accepted": False, "reason": "UNKNOWN_DEVICE", "distance_m": None}, [alert]

        if amb.get("revoked"):
            alert = {
                "event_type": "REVOKED_DEVICE",
                "severity": "HIGH",
                "amb_id": amb_id,
                "junction_id": None,
                "message": f"Blocked beacon from revoked device '{amb_id}'.",
            }
            return {"accepted": False, "reason": "DEVICE_REVOKED", "distance_m": None}, [alert]

        if not verify_beacon_signature(
            amb["secret"], sig, amb_id, lat, lon, heading, speed_kmh, ts, nonce, emergency
        ):
            alert = {
                "event_type": "INVALID_SIGNATURE",
                "severity": "CRITICAL",
                "amb_id": amb_id,
                "junction_id": None,
                "message": f"HMAC-SHA256 mismatch for '{amb_id}' — possible RF spoofing attempt.",
            }
            return {"accepted": False, "reason": "INVALID_HMAC", "distance_m": None}, [alert]

        # Replay guard
        prev_nonce = self.last_nonce.get(amb_id, 0)
        if nonce <= prev_nonce:
            alert = {
                "event_type": "REPLAY_ATTACK",
                "severity": "HIGH",
                "amb_id": amb_id,
                "junction_id": None,
                "message": f"Replay rejected for '{amb_id}' (nonce {nonce} <= {prev_nonce}).",
            }
            return {"accepted": False, "reason": "REPLAY_NONCE", "distance_m": None}, [alert]
        self.last_nonce[amb_id] = nonce
        if self.persist_nonce:
            self.persist_nonce(amb_id, nonce)

        # Record verified live position for dashboard map
        self.positions[amb_id] = {
            "amb_id": amb_id,
            "callsign": amb["callsign"],
            "lat": lat,
            "lon": lon,
            "heading": heading,
            "speed_kmh": speed_kmh,
            "emergency": emergency,
            "active_dispatch": amb["active_dispatch"],
            "revoked": amb["revoked"],
            "updated_at": t,
        }

        if not emergency:
            return {"accepted": True, "reason": "STANDBY", "distance_m": None}, alerts

        # Find closest junction
        nearest = min(
            self.junctions.values(),
            key=lambda j: haversine_meters(lat, lon, j.lat, j.lon),
        )
        dist_m = haversine_meters(lat, lon, nearest.lat, nearest.lon)

        if dist_m > nearest.geofence_m:
            return {
                "accepted": True,
                "reason": "OUTSIDE_GEOFENCE",
                "junction_id": nearest.junction_id,
                "distance_m": round(dist_m, 1),
            }, alerts

        # --- Anti-Misuse Gates inside 100 m geofence ---
        if not amb.get("active_dispatch"):
            alerts.append({
                "event_type": "NO_ACTIVE_DISPATCH",
                "severity": "HIGH",
                "amb_id": amb_id,
                "junction_id": nearest.junction_id,
                "message": f"Blocked '{amb_id}' inside {nearest.junction_id} geofence: no active dispatch ticket.",
            })
            return {
                "accepted": False,
                "reason": "NO_ACTIVE_DISPATCH",
                "junction_id": nearest.junction_id,
                "distance_m": round(dist_m, 1),
            }, alerts

        if speed_kmh < self.MIN_SPEED_KMH:
            alerts.append({
                "event_type": "STATIONARY_MISUSE",
                "severity": "MEDIUM",
                "amb_id": amb_id,
                "junction_id": nearest.junction_id,
                "message": f"Blocked stationary override by '{amb_id}' ({speed_kmh:.1f} km/h < {self.MIN_SPEED_KMH} km/h).",
            })
            return {
                "accepted": False,
                "reason": "STATIONARY_TRIGGER",
                "junction_id": nearest.junction_id,
                "distance_m": round(dist_m, 1),
            }, alerts

        # Check heading aligns toward the junction (avoid firing when already passed / moving away!)
        to_junc = bearing_deg(lat, lon, nearest.lat, nearest.lon)
        if dist_m > 12.0 and angular_diff_deg(heading, to_junc) > 45.0:
            alerts.append({
                "event_type": "HEADING_AWAY_IGNORED",
                "severity": "INFO",
                "amb_id": amb_id,
                "junction_id": nearest.junction_id,
                "message": f"Ignored '{amb_id}' ({dist_m:.0f} m): moving away from {nearest.junction_id} (heading {heading:.0f}° vs target {to_junc:.0f}°).",
            })
            return {
                "accepted": True,
                "reason": "MOVING_AWAY",
                "junction_id": nearest.junction_id,
                "distance_m": round(dist_m, 1),
            }, alerts

        lane = heading_to_approach_lane(heading, self.HEADING_TOL_DEG)
        if lane is None:
            return {
                "accepted": False,
                "reason": "LANE_MISMATCH",
                "junction_id": nearest.junction_id,
                "distance_m": round(dist_m, 1),
            }, alerts

        if nearest.manual_override:
            return {
                "accepted": False,
                "reason": "MANUAL_OVERRIDE_ACTIVE",
                "junction_id": nearest.junction_id,
                "distance_m": round(dist_m, 1),
            }, alerts

        # Multi-ambulance FCFS arbitration
        if nearest.preempted_by and nearest.preempted_by != amb_id:
            if not any(q["amb_id"] == amb_id for q in nearest.queue):
                nearest.queue.append({
                    "amb_id": amb_id,
                    "lane": lane,
                    "queued_at": t,
                })
                alerts.append({
                    "event_type": "MULTI_AMBULANCE_QUEUED",
                    "severity": "MEDIUM",
                    "amb_id": amb_id,
                    "junction_id": nearest.junction_id,
                    "message": f"Conflict at {nearest.junction_id}: {amb_id} queued (FCFS) behind {nearest.preempted_by}.",
                })
            else:
                # Keep the queued entry's liveness fresh while it waits its turn.
                for q in nearest.queue:
                    if q["amb_id"] == amb_id:
                        q["queued_at"] = t
                        break
            return {
                "accepted": True,
                "reason": "QUEUED_BEHIND_ACTIVE",
                "junction_id": nearest.junction_id,
                "distance_m": round(dist_m, 1),
                "holder": nearest.preempted_by,
            }, alerts

        # Authorize & transition safely
        is_new_preempt = nearest.preempted_by != amb_id
        if is_new_preempt:
            # Rate limit: at most 8 NEW preemption triggers per unit per 60 s
            # (repeat beacons from the current holder do not count).
            hist = [x for x in self.trigger_times.get(amb_id, []) if t - x < 60.0]
            self.trigger_times[amb_id] = hist
            if len(hist) >= 8:
                alerts.append({
                    "event_type": "RATE_LIMITED",
                    "severity": "HIGH",
                    "amb_id": amb_id,
                    "junction_id": nearest.junction_id,
                    "message": f"Rate-limited '{amb_id}': more than 8 new preemption triggers in 60 s at {nearest.junction_id}.",
                })
                return {
                    "accepted": False,
                    "reason": "RATE_LIMITED",
                    "junction_id": nearest.junction_id,
                    "distance_m": round(dist_m, 1),
                }, alerts
        nearest.preempted_by = amb_id
        nearest.last_beacon_at = t

        if is_new_preempt:
            self.trigger_times[amb_id].append(t)
            nearest.preemption_count += 1
            nearest.estimated_delay_saved_s += self.AVG_SIGNAL_WAIT_SAVED_S
            if nearest.active_lane == lane and nearest.phase_state == "NORMAL_GREEN":
                nearest.phase_state = "PREEMPT_GREEN"
                nearest.phase_changed_at = t
                nearest.set_lights_for_lane(lane, "G")
                alerts.append({
                    "event_type": "PREEMPT_EXTENDED",
                    "severity": "INFO",
                    "amb_id": amb_id,
                    "junction_id": nearest.junction_id,
                    "message": f"Extended existing GREEN on {lane} lane at {nearest.junction_id} for {amb_id} ({dist_m:.0f} m).",
                })
            else:
                nearest.pending_lane = lane
                nearest.phase_state = "PREEMPT_AMBER"
                nearest.phase_changed_at = t
                nearest.set_lights_for_lane(nearest.active_lane, "Y")
                alerts.append({
                    "event_type": "PREEMPT_TRIGGERED",
                    "severity": "INFO",
                    "amb_id": amb_id,
                    "junction_id": nearest.junction_id,
                    "message": f"Preemption authorized for {amb_id} ({dist_m:.0f} m, lane {lane}): Amber clearance started at {nearest.junction_id}.",
                })

        return {
            "accepted": True,
            "reason": "PREEMPT_AUTHORIZED",
            "junction_id": nearest.junction_id,
            "lane": lane,
            "distance_m": round(dist_m, 1),
            "phase_state": nearest.phase_state,
        }, alerts

    def force_normal(self, junction_id: str) -> bool:
        """Hold the junction under manual control: no new preemptions accepted."""
        j = self.junctions.get(junction_id)
        if not j:
            return False
        j.preempted_by = None
        j.pending_lane = None
        j.queue.clear()
        j.manual_override = True
        j.phase_state = "NORMAL_AMBER"
        j.phase_changed_at = time.time()
        j.set_lights_for_lane(j.active_lane, "Y")
        return True

    def resume_normal(self, junction_id: str) -> bool:
        """Release a manual hold and return to the normal green cycle."""
        j = self.junctions.get(junction_id)
        if not j:
            return False
        j.manual_override = False
        j.preempted_by = None
        j.pending_lane = None
        j.queue.clear()
        j.phase_state = "NORMAL_GREEN"
        j.phase_changed_at = time.time()
        j.set_lights_for_lane(j.active_lane, "G")
        return True

    def snapshot(self) -> dict:
        return {
            "ts": time.time(),
            "junctions": [j.to_dict() for j in self.junctions.values()],
            "ambulances": [
                {
                    "amb_id": a["amb_id"],
                    "callsign": a["callsign"],
                    "hospital": a["hospital"],
                    "active_dispatch": a["active_dispatch"],
                    "revoked": a["revoked"],
                    "position": self.positions.get(a["amb_id"]),
                }
                for a in self.ambulances.values()
            ],
        }
