"""SQLite hash-chained tamper-evident audit log for LifeLane."""
from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import List, Optional

DB_PATH = Path(__file__).parent / "lifelane_audit.db"


def _chain_hash(
    prev_hash: str,
    ts: float,
    event_type: str,
    severity: str,
    amb_id: Optional[str],
    junction_id: Optional[str],
    message: str,
) -> str:
    """Hash this event together with the previous row to detect tampering."""
    payload = "|".join(
        str(v) for v in (prev_hash, ts, event_type, severity, amb_id or "", junction_id or "", message)
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class AuditStore:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        # Serializes the read-prev-hash + insert sequence so two writers can
        # never fork the chain (both must not read the same prev_hash).
        self._log_lock = threading.Lock()
        self._init_db()

    @contextmanager
    def _conn(self):
        """Yield a connection and always close it (Windows keeps locked files otherwise)."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    event_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    amb_id TEXT,
                    junction_id TEXT,
                    message TEXT NOT NULL,
                    prev_hash TEXT NOT NULL DEFAULT '',
                    row_hash TEXT NOT NULL DEFAULT ''
                )
                """
            )
            # Migrate databases created before hash chaining was added.
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(audit_events)")}
            added_columns = False
            if "prev_hash" not in cols:
                conn.execute("ALTER TABLE audit_events ADD COLUMN prev_hash TEXT NOT NULL DEFAULT ''")
                added_columns = True
            if "row_hash" not in cols:
                conn.execute("ALTER TABLE audit_events ADD COLUMN row_hash TEXT NOT NULL DEFAULT ''")
                added_columns = True
            if added_columns:
                rows = conn.execute(
                    "SELECT id, ts, event_type, severity, amb_id, junction_id, message "
                    "FROM audit_events ORDER BY id"
                ).fetchall()
                prev = ""
                for row in rows:
                    digest = _chain_hash(
                        prev, row["ts"], row["event_type"], row["severity"],
                        row["amb_id"], row["junction_id"], row["message"],
                    )
                    conn.execute(
                        "UPDATE audit_events SET prev_hash = ?, row_hash = ? WHERE id = ?",
                        (prev, digest, row["id"]),
                    )
                    prev = digest
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def log(
        self,
        event_type: str,
        severity: str,
        message: str,
        amb_id: Optional[str] = None,
        junction_id: Optional[str] = None,
        ts: Optional[float] = None,
    ) -> dict:
        stamp = ts if ts is not None else time.time()
        with self._log_lock, self._conn() as conn:
            last = conn.execute(
                "SELECT row_hash FROM audit_events ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = last["row_hash"] if last else ""
            digest = _chain_hash(prev_hash, stamp, event_type, severity, amb_id, junction_id, message)
            cur = conn.execute(
                "INSERT INTO audit_events "
                "(ts, event_type, severity, amb_id, junction_id, message, prev_hash, row_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (stamp, event_type, severity, amb_id, junction_id, message, prev_hash, digest),
            )
            row_id = cur.lastrowid
            # Anchor the chain head + row count so truncation (e.g. deleting
            # the tail rows, or wiping the table) is detectable by verify.
            count = conn.execute("SELECT COUNT(*) AS n FROM audit_events").fetchone()["n"]
            for key, value in (("audit_head", digest), ("audit_count", str(count))):
                conn.execute(
                    "INSERT INTO state (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, value),
                )
            conn.commit()
        return {
            "id": row_id,
            "ts": stamp,
            "event_type": event_type,
            "severity": severity,
            "amb_id": amb_id,
            "junction_id": junction_id,
            "message": message,
            "prev_hash": prev_hash,
            "row_hash": digest,
        }

    def get_state(self, key: str) -> Optional[str]:
        """Read a persisted scalar (e.g. last nonce for an ambulance)."""
        with self._conn() as conn:
            row = conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_state(self, key: str, value: str) -> None:
        """Upsert a persisted scalar; survives backend restarts."""
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO state (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            conn.commit()

    def recent(self, limit: int = 80) -> List[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, ts, event_type, severity, amb_id, junction_id, message, prev_hash, row_hash "
                "FROM audit_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def verify_chain(self) -> dict:
        """Recompute the hash chain; a mismatch means a row was altered or removed."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, ts, event_type, severity, amb_id, junction_id, message, prev_hash, row_hash "
                "FROM audit_events ORDER BY id"
            ).fetchall()
        prev = ""
        for index, row in enumerate(rows):
            expected = _chain_hash(
                prev, row["ts"], row["event_type"], row["severity"],
                row["amb_id"], row["junction_id"], row["message"],
            )
            if row["prev_hash"] != prev or row["row_hash"] != expected:
                return {
                    "ok": False,
                    "checked": index,
                    "total": len(rows),
                    "first_mismatch_id": row["id"],
                    "detail": "hash_mismatch",
                }
            prev = row["row_hash"]
        # Truncation check: the stored anchor head/count must match the rows
        # actually present (catches tail deletion or a full table wipe).
        anchored_head = self.get_state("audit_head")
        anchored_count = self.get_state("audit_count")
        if anchored_head is not None and (
            anchored_head != prev
            or anchored_count is None
            or int(anchored_count) != len(rows)
        ):
            return {
                "ok": False,
                "checked": len(rows),
                "total": len(rows),
                "first_mismatch_id": None,
                "detail": "truncated_or_cleared",
            }
        return {"ok": True, "checked": len(rows), "total": len(rows), "first_mismatch_id": None}
