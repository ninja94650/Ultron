"""Append-only, tamper-evident local audit log for Guardian and agent events."""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.config import data_path


class AuditLog:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = str(db_path or data_path("mission_control.sqlite3"))
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 10000")
        return conn

    @contextmanager
    def _connection(self):
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize(self) -> None:
        with self._connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    occurred_at TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    action_id TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_events(occurred_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_events(action_id)")

    def append(
        self,
        event_type: str,
        payload: dict[str, Any] | None = None,
        *,
        actor: str = "ultron",
        action_id: str = "",
        event_id: str | None = None,
    ) -> dict[str, Any]:
        import uuid

        event_id = event_id or str(uuid.uuid4())
        occurred_at = datetime.now(timezone.utc).isoformat()
        payload_json = json.dumps(payload or {}, sort_keys=True, separators=(",", ":"), default=str)
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT event_hash FROM audit_events ORDER BY id DESC LIMIT 1").fetchone()
            previous_hash = row["event_hash"] if row else "0" * 64
            digest_input = "|".join((event_id, occurred_at, actor, event_type, action_id, payload_json, previous_hash))
            event_hash = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()
            conn.execute(
                """
                INSERT INTO audit_events
                    (event_id, occurred_at, actor, event_type, action_id, payload_json, previous_hash, event_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, occurred_at, actor, event_type, action_id, payload_json, previous_hash, event_hash),
            )
        return {
            "event_id": event_id,
            "occurred_at": occurred_at,
            "actor": actor,
            "event_type": event_type,
            "action_id": action_id,
            "payload": payload or {},
            "event_hash": event_hash,
        }

    def list_events(self, *, limit: int = 100, action_id: str | None = None) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 5000))
        with self._connect() as conn:
            if action_id:
                rows = conn.execute(
                    "SELECT * FROM audit_events WHERE action_id = ? ORDER BY id DESC LIMIT ?",
                    (action_id, limit),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [
            {
                "event_id": row["event_id"],
                "occurred_at": row["occurred_at"],
                "actor": row["actor"],
                "event_type": row["event_type"],
                "action_id": row["action_id"],
                "payload": json.loads(row["payload_json"]),
                "previous_hash": row["previous_hash"],
                "event_hash": row["event_hash"],
            }
            for row in rows
        ]

    def verify_chain(self) -> bool:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM audit_events ORDER BY id ASC").fetchall()
        previous_hash = "0" * 64
        for row in rows:
            if row["previous_hash"] != previous_hash:
                return False
            digest_input = "|".join(
                (
                    row["event_id"],
                    row["occurred_at"],
                    row["actor"],
                    row["event_type"],
                    row["action_id"],
                    row["payload_json"],
                    previous_hash,
                )
            )
            expected = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()
            if expected != row["event_hash"]:
                return False
            previous_hash = row["event_hash"]
        return True
