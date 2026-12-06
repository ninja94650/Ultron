"""Intelligent task scheduler for ULTRON (Section E).

Supports:
- Priority ordering (lower numeric priority runs first; urgent/user tasks = 0..1)
- Dependency DAG ordering (depends_on) and concurrent execution of independent tasks
- Duplicate job prevention via idempotency_key
- Task cancellation & deadline/timeout enforcement
- Checkpointing / resume for recoverable tasks (SQLite-backed)
- Resource-aware admission via ResourceManager
- Throttled progress reporting
"""

from __future__ import annotations

import heapq
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

from core.config import data_path
from core.resource_manager import ResourceManager

log = logging.getLogger(__name__)


@dataclass
class ScheduledTask:
    task_id: str
    name: str
    fn: Callable[..., Any]
    args: tuple[Any, ...] = field(default_factory=tuple)
    kwargs: dict[str, Any] = field(default_factory=dict)
    priority: int = 5  # 0 = urgent/user, 5 = normal, 10 = background
    depends_on: tuple[str, ...] = field(default_factory=tuple)
    idempotency_key: str | None = None
    timeout_sec: float | None = None
    deadline: float | None = None
    status: str = "pending"  # pending | running | completed | failed | cancelled
    result: Any = None
    error: str | None = None
    checkpoint: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.monotonic)


class TaskScheduler:
    """DAG + priority + idempotency-aware concurrent task scheduler."""

    def __init__(
        self,
        resource_manager: ResourceManager | None = None,
        db_path: str | None = None,
        max_queue_size: int = 128,
        on_progress: Callable[[str, str, float], None] | None = None,
        progress_min_interval_sec: float = 1.0,
    ) -> None:
        self.resources = resource_manager or ResourceManager()
        self.max_queue_size = max(1, max_queue_size)
        self.on_progress = on_progress
        self.progress_min_interval_sec = progress_min_interval_sec

        raw_db = db_path or os.getenv("ULTRON_TASKS_DB") or data_path("ultron_tasks.sqlite3")
        self.db_path = Path(raw_db).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

        self._lock = threading.RLock()
        self._tasks: dict[str, ScheduledTask] = {}
        self._idempotency: dict[str, str] = {}
        self._heap: list[tuple[int, float, str]] = []
        self._futures: dict[str, Future[Any]] = {}
        self._last_progress_ts: dict[str, float] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=self.resources.max_concurrent_tasks,
            thread_name_prefix="ultron-task",
        )
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._dispatcher: threading.Thread | None = None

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
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS task_checkpoints (
                    task_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    checkpoint_json TEXT NOT NULL DEFAULT '{}',
                    updated_at REAL NOT NULL
                )
                """
            )

    # ------------------------------------------------------------ lifecycle --
    def start(self) -> None:
        if self._dispatcher and self._dispatcher.is_alive():
            return
        self._stop.clear()
        self._dispatcher = threading.Thread(target=self._dispatch_loop, name="ultron-task-dispatch", daemon=True)
        self._dispatcher.start()

    def stop(self, wait: bool = False) -> None:
        self._stop.set()
        self._wake.set()
        if wait and self._dispatcher:
            self._dispatcher.join(timeout=3.0)
        self._executor.shutdown(wait=wait, cancel_futures=True)

    # ------------------------------------------------------------ submission --
    def submit(
        self,
        name: str,
        fn: Callable[..., Any],
        *args: Any,
        priority: int = 5,
        depends_on: tuple[str, ...] | list[str] = (),
        idempotency_key: str | None = None,
        timeout_sec: float | None = None,
        **kwargs: Any,
    ) -> str:
        with self._lock:
            if idempotency_key and idempotency_key in self._idempotency:
                existing_id = self._idempotency[idempotency_key]
                existing = self._tasks.get(existing_id)
                if existing and existing.status in ("pending", "running", "completed"):
                    return existing_id

            active_pending = sum(1 for t in self._tasks.values() if t.status in ("pending", "running"))
            if active_pending >= self.max_queue_size:
                raise RuntimeError(f"Task queue full ({self.max_queue_size} active/pending tasks)")

            task_id = uuid.uuid4().hex[:12]
            deadline = (time.monotonic() + timeout_sec) if timeout_sec else None
            task = ScheduledTask(
                task_id=task_id,
                name=name,
                fn=fn,
                args=args,
                kwargs=kwargs,
                priority=priority,
                depends_on=tuple(depends_on),
                idempotency_key=idempotency_key,
                timeout_sec=timeout_sec,
                deadline=deadline,
            )
            self._tasks[task_id] = task
            if idempotency_key:
                self._idempotency[idempotency_key] = task_id
            heapq.heappush(self._heap, (priority, task.created_at, task_id))
            self._save_checkpoint(task_id, name, "pending", {})

        self._wake.set()
        return task_id

    def cancel(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status in ("completed", "failed", "cancelled"):
                return False
            task.status = "cancelled"
            fut = self._futures.get(task_id)
            if fut is not None:
                fut.cancel()
            self._save_checkpoint(task_id, task.name, "cancelled", task.checkpoint)
        self._wake.set()
        return True

    def get(self, task_id: str) -> ScheduledTask | None:
        with self._lock:
            return self._tasks.get(task_id)

    def wait(self, task_id: str, timeout: float | None = None) -> ScheduledTask | None:
        end = None if timeout is None else (time.monotonic() + timeout)
        while True:
            with self._lock:
                task = self._tasks.get(task_id)
                if task is None or task.status in ("completed", "failed", "cancelled"):
                    return task
            if end is not None and time.monotonic() >= end:
                return self.get(task_id)
            time.sleep(0.02)

    def save_checkpoint(self, task_id: str, data: dict[str, Any]) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            name = task.name if task else task_id
            status = task.status if task else "running"
            if task:
                task.checkpoint.update(data)
            self._save_checkpoint(task_id, name, status, task.checkpoint if task else data)

    def load_checkpoint(self, task_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT status, checkpoint_json FROM task_checkpoints WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        if row is None:
            return None
        return {"status": row["status"], "checkpoint": json.loads(row["checkpoint_json"])}

    def report_progress(self, task_id: str, message: str, fraction: float) -> None:
        if self.on_progress is None:
            return
        now = time.monotonic()
        with self._lock:
            last = self._last_progress_ts.get(task_id, 0.0)
            if fraction < 1.0 and (now - last) < self.progress_min_interval_sec:
                return
            self._last_progress_ts[task_id] = now
        try:
            self.on_progress(task_id, message, max(0.0, min(1.0, fraction)))
        except Exception:
            pass

    def _save_checkpoint(self, task_id: str, name: str, status: str, checkpoint: dict[str, Any]) -> None:
        try:
            with self._conn() as conn:
                conn.execute(
                    """
                    INSERT INTO task_checkpoints (task_id, name, status, checkpoint_json, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(task_id) DO UPDATE SET
                        status = excluded.status,
                        checkpoint_json = excluded.checkpoint_json,
                        updated_at = excluded.updated_at
                    """,
                    (task_id, name, status, json.dumps(checkpoint), time.time()),
                )
        except Exception as exc:
            log.debug("Checkpoint save failed for %s: %s", task_id, exc)

    # ------------------------------------------------------------ dispatch --
    def _deps_ready(self, task: ScheduledTask) -> tuple[bool, str | None]:
        for dep_id in task.depends_on:
            dep = self._tasks.get(dep_id)
            if dep is None:
                return False, f"Unknown dependency {dep_id}"
            if dep.status in ("failed", "cancelled"):
                return False, f"Dependency {dep_id} {dep.status}"
            if dep.status != "completed":
                return False, None
        return True, None

    def _dispatch_loop(self) -> None:
        while not self._stop.is_set():
            dispatched = self._dispatch_ready()
            if not dispatched:
                self._wake.wait(timeout=0.1)
                self._wake.clear()

    def _dispatch_ready(self) -> int:
        count = 0
        deferred: list[tuple[int, float, str]] = []
        now = time.monotonic()
        with self._lock:
            limit = self.resources.effective_concurrency()
            running = sum(1 for t in self._tasks.values() if t.status == "running")
            while self._heap and running < limit:
                prio, ts, task_id = heapq.heappop(self._heap)
                task = self._tasks.get(task_id)
                if not task or task.status != "pending":
                    continue
                if task.deadline is not None and now > task.deadline:
                    task.status = "failed"
                    task.error = "Deadline exceeded before execution"
                    self._save_checkpoint(task_id, task.name, "failed", task.checkpoint)
                    continue
                ready, dep_err = self._deps_ready(task)
                if dep_err:
                    task.status = "failed"
                    task.error = dep_err
                    self._save_checkpoint(task_id, task.name, "failed", task.checkpoint)
                    continue
                if not ready:
                    deferred.append((prio, ts, task_id))
                    continue

                task.status = "running"
                running += 1
                count += 1
                self._futures[task_id] = self._executor.submit(self._run_task, task)

            for item in deferred:
                heapq.heappush(self._heap, item)
        return count

    def _run_task(self, task: ScheduledTask) -> None:
        if not self.resources.acquire_task_slot(timeout=5.0):
            with self._lock:
                task.status = "failed"
                task.error = "Resource slot timeout"
            self._wake.set()
            return
        t0 = time.perf_counter()
        try:
            if task.status == "cancelled":
                return
            result = task.fn(*task.args, **task.kwargs)
            with self._lock:
                if task.status != "cancelled":
                    task.result = result
                    task.status = "completed"
                    self._save_checkpoint(task.task_id, task.name, "completed", task.checkpoint)
        except Exception as exc:
            with self._lock:
                if task.status != "cancelled":
                    task.status = "failed"
                    task.error = str(exc)
                    self._save_checkpoint(task.task_id, task.name, "failed", task.checkpoint)
        finally:
            self.resources.record_latency(f"task:{task.name}", (time.perf_counter() - t0) * 1000)
            self.resources.release_task_slot()
            self._wake.set()
