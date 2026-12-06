"""Persistent reminders & timers for ULTRON (SQLite-backed, survive restarts)."""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Iterator

from core.config import data_path


import logging

log = logging.getLogger(__name__)


@dataclass
class Reminder:
    id: int
    text: str
    due_at: datetime
    kind: str  # "reminder" | "timer"
    missed: bool = False


class ReminderScheduler:
    def __init__(
        self,
        on_fire: Callable[[Reminder], None],
        db_path: str | None = None,
        poll_sec: float = 1.0,
    ) -> None:
        raw = db_path or os.getenv("ULTRON_ASSISTANT_DB") or data_path("ultron_assistant.sqlite3")
        self.db_path = Path(raw).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.on_fire = on_fire
        self.poll_sec = poll_sec
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._init_db()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'reminder',
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )

    @staticmethod
    def _row(row: sqlite3.Row) -> Reminder:
        return Reminder(
            id=int(row["id"]), text=row["text"], due_at=datetime.fromisoformat(row["due_at"]), kind=row["kind"]
        )

    # --------------------------------------------------------------- API --
    def add(self, text: str, due_at: datetime, kind: str = "reminder") -> int:
        cleaned = " ".join(text.split()).strip() or ("Timer" if kind == "timer" else "Reminder")
        with self._lock, self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (text, due_at, kind, created_at) VALUES (?, ?, ?, ?)",
                (cleaned[:500], due_at.replace(microsecond=0).isoformat(), kind, datetime.now().isoformat()),
            )
            return int(cur.lastrowid or 0)

    def pending(self) -> list[Reminder]:
        with self._lock, self._conn() as conn:
            rows = conn.execute("SELECT * FROM reminders WHERE done = 0 ORDER BY due_at ASC").fetchall()
        return [self._row(r) for r in rows]

    def cancel(self, reminder_id: int) -> bool:
        with self._lock, self._conn() as conn:
            cur = conn.execute("UPDATE reminders SET done = 1 WHERE id = ? AND done = 0", (int(reminder_id),))
            return (cur.rowcount or 0) > 0

    def cancel_matching(self, needle: str) -> list[Reminder]:
        """Cancel every pending reminder whose text contains ``needle`` (case-insensitive)."""
        needle = needle.strip().lower()
        cancelled: list[Reminder] = []
        for r in self.pending():
            if needle and needle in r.text.lower() and self.cancel(r.id):
                cancelled.append(r)
        return cancelled

    def cancel_all(self) -> int:
        with self._lock, self._conn() as conn:
            cur = conn.execute("UPDATE reminders SET done = 1 WHERE done = 0")
            return int(cur.rowcount or 0)

    def due(self, now: datetime | None = None) -> list[Reminder]:
        now = now or datetime.now()
        return [r for r in self.pending() if r.due_at <= now]

    # ---------------------------------------------------------- scheduler --
    def _fire_due(self, now: datetime | None = None, startup: bool = False) -> int:
        now = now or datetime.now()
        fired = 0
        for r in self.due(now):
            # Mark done first: a crashing callback must never cause an alarm to repeat forever.
            if not self.cancel(r.id):
                continue
            r.missed = startup and (now - r.due_at) > timedelta(seconds=90)
            try:
                self.on_fire(r)
            except Exception as exc:
                log.warning(f"[Scheduler] on_fire failed for reminder #{r.id}: {exc}")
            fired += 1
        return fired

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()

        def _run() -> None:
            self._fire_due(startup=True)
            while not self._stop.wait(self.poll_sec):
                self._fire_due()

        self._thread = threading.Thread(target=_run, name="ultron-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
