"""SQLite immutable audit log for LifeLane."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import List, Optional

DB_PATH = Path(__file__).parent / "lifelane_audit.db"


class AuditStore:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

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
                    message TEXT NOT NULL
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
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO audit_events (ts, event_type, severity, amb_id, junction_id, message) VALUES (?, ?, ?, ?, ?, ?)",
                (stamp, event_type, severity, amb_id, junction_id, message),
            )
            conn.commit()
            row_id = cur.lastrowid
        return {
            "id": row_id,
            "ts": stamp,
            "event_type": event_type,
            "severity": severity,
            "amb_id": amb_id,
            "junction_id": junction_id,
            "message": message,
        }

    def recent(self, limit: int = 80) -> List[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, ts, event_type, severity, amb_id, junction_id, message "
                "FROM audit_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def clear(self) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM audit_events")
            conn.commit()
