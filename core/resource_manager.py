"""Desktop-aware resource management for ULTRON.

Tracks CPU, RAM, GPU/VRAM (optional), disk, model load/inference latencies,
bounded concurrency, TTL response caching, and graceful low-memory degradation.
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Generic, TypeVar

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]

log = logging.getLogger(__name__)
T = TypeVar("T")


@dataclass(frozen=True)
class ResourceSnapshot:
    cpu_percent: float = 0.0
    ram_percent: float = 0.0
    ram_available_mb: float = 0.0
    disk_free_gb: float = 0.0
    gpu_vram_free_mb: float | None = None
    active_tasks: int = 0
    loaded_models: int = 0
    low_memory: bool = False


@dataclass
class _CacheEntry(Generic[T]):
    value: T
    expires_at: float


class TTLCache(Generic[T]):
    """Bounded LRU+TTL cache with explicit key/prefix invalidation."""

    def __init__(self, max_entries: int = 256, default_ttl_sec: float = 300.0) -> None:
        self.max_entries = max(1, max_entries)
        self.default_ttl_sec = max(1.0, default_ttl_sec)
        self._data: OrderedDict[str, _CacheEntry[T]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> T | None:
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                self.misses += 1
                return None
            if entry.expires_at <= now:
                del self._data[key]
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return entry.value

    def set(self, key: str, value: T, ttl_sec: float | None = None) -> None:
        ttl = self.default_ttl_sec if ttl_sec is None else max(0.1, ttl_sec)
        with self._lock:
            self._data[key] = _CacheEntry(value=value, expires_at=time.monotonic() + ttl)
            self._data.move_to_end(key)
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)

    def invalidate(self, key_prefix: str = "") -> int:
        with self._lock:
            if not key_prefix:
                count = len(self._data)
                self._data.clear()
                return count
            keys = [k for k in self._data if k.startswith(key_prefix)]
            for k in keys:
                del self._data[k]
            return len(keys)

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"size": len(self._data), "hits": self.hits, "misses": self.misses}


@dataclass
class _LoadedModel:
    name: str
    provider: str
    loaded_at: float
    last_used_at: float
    load_time_ms: float
    session: Any = None
    unload_fn: Callable[[], None] | None = None


class ResourceManager:
    """Coordinates desktop resource budgets, model lifecycle, and bounded concurrency."""

    def __init__(
        self,
        max_concurrent_tasks: int | None = None,
        max_concurrent_models: int | None = None,
        model_idle_sec: float | None = None,
        low_ram_threshold_pct: float = 85.0,
    ) -> None:
        self.max_concurrent_tasks = max(
            1, max_concurrent_tasks or int(os.getenv("ULTRON_MAX_CONCURRENT_TASKS", "4"))
        )
        self.max_concurrent_models = max(
            1, max_concurrent_models or int(os.getenv("ULTRON_MAX_CONCURRENT_MODELS", "1"))
        )
        self.model_idle_sec = float(
            model_idle_sec if model_idle_sec is not None else os.getenv("ULTRON_MODEL_IDLE_SEC", "300")
        )
        self.low_ram_threshold_pct = low_ram_threshold_pct

        self._task_sem = threading.Semaphore(self.max_concurrent_tasks)
        self._lock = threading.RLock()
        self._active_tasks = 0
        self._models: dict[str, _LoadedModel] = {}
        self._metrics: dict[str, list[float]] = field(default_factory=dict) if False else {}
        self.cache: TTLCache[Any] = TTLCache(
            max_entries=int(os.getenv("ULTRON_CACHE_MAX_ENTRIES", "256")),
            default_ttl_sec=float(os.getenv("ULTRON_CACHE_TTL_SEC", "300")),
        )
        self._startup_ts = time.monotonic()

    def snapshot(self) -> ResourceSnapshot:
        cpu = 0.0
        ram_pct = 0.0
        ram_avail_mb = 0.0
        if psutil is not None:
            try:
                cpu = float(psutil.cpu_percent(interval=None))
                vm = psutil.virtual_memory()
                ram_pct = float(vm.percent)
                ram_avail_mb = float(vm.available) / (1024 * 1024)
            except Exception:
                pass
        disk_free_gb = 0.0
        try:
            usage = shutil.disk_usage(os.path.abspath(os.sep))
            disk_free_gb = round(usage.free / (1024**3), 2)
        except Exception:
            pass
        with self._lock:
            active = self._active_tasks
            loaded = len(self._models)
        low_mem = ram_pct >= self.low_ram_threshold_pct or (0 < ram_avail_mb < 1024)
        return ResourceSnapshot(
            cpu_percent=cpu,
            ram_percent=ram_pct,
            ram_available_mb=round(ram_avail_mb, 1),
            disk_free_gb=disk_free_gb,
            gpu_vram_free_mb=None,
            active_tasks=active,
            loaded_models=loaded,
            low_memory=low_mem,
        )

    def is_low_memory(self) -> bool:
        return self.snapshot().low_memory

    def effective_concurrency(self) -> int:
        return 1 if self.is_low_memory() else self.max_concurrent_tasks

    def acquire_task_slot(self, timeout: float = 5.0) -> bool:
        acquired = self._task_sem.acquire(timeout=timeout)
        if acquired:
            with self._lock:
                self._active_tasks += 1
        return acquired

    def release_task_slot(self) -> None:
        with self._lock:
            self._active_tasks = max(0, self._active_tasks - 1)
        self._task_sem.release()

    def register_model_session(
        self,
        key: str,
        provider: str,
        session: Any = None,
        load_time_ms: float = 0.0,
        unload_fn: Callable[[], None] | None = None,
    ) -> Any:
        now = time.monotonic()
        with self._lock:
            if key not in self._models and len(self._models) >= self.max_concurrent_models:
                self._evict_oldest_model_locked()
            self._models[key] = _LoadedModel(
                name=key,
                provider=provider,
                loaded_at=now,
                last_used_at=now,
                load_time_ms=load_time_ms,
                session=session,
                unload_fn=unload_fn,
            )
            return session

    def get_model_session(self, key: str) -> Any | None:
        with self._lock:
            entry = self._models.get(key)
            if entry is None:
                return None
            entry.last_used_at = time.monotonic()
            return entry.session

    def unload_idle_models(self, max_idle_sec: float | None = None) -> list[str]:
        limit = self.model_idle_sec if max_idle_sec is None else max_idle_sec
        now = time.monotonic()
        unloaded: list[str] = []
        with self._lock:
            stale = [k for k, v in self._models.items() if (now - v.last_used_at) >= limit]
            for k in stale:
                entry = self._models.pop(k)
                if entry.unload_fn is not None:
                    try:
                        entry.unload_fn()
                    except Exception as exc:
                        log.debug("Model unload callback failed for %s: %s", k, exc)
                unloaded.append(k)
        return unloaded

    def _evict_oldest_model_locked(self) -> None:
        if not self._models:
            return
        oldest_key = min(self._models, key=lambda k: self._models[k].last_used_at)
        entry = self._models.pop(oldest_key)
        if entry.unload_fn is not None:
            try:
                entry.unload_fn()
            except Exception:
                pass

    def record_latency(self, metric: str, ms: float) -> None:
        with self._lock:
            bucket = self._metrics.setdefault(metric, [])
            bucket.append(round(ms, 2))
            if len(bucket) > 100:
                del bucket[:-100]

    def degrade_if_needed(self) -> bool:
        """Shed cache entries and idle models when memory pressure is high."""
        if not self.is_low_memory():
            return False
        self.unload_idle_models(max_idle_sec=0.0)
        self.cache.invalidate()
        return True

    def report(self) -> dict[str, Any]:
        snap = self.snapshot()
        with self._lock:
            latencies = {
                k: {
                    "count": len(v),
                    "avg_ms": round(sum(v) / len(v), 2),
                    "max_ms": max(v),
                }
                for k, v in self._metrics.items()
                if v
            }
        return {
            "uptime_sec": round(time.monotonic() - self._startup_ts, 2),
            "snapshot": snap.__dict__,
            "cache": self.cache.stats(),
            "latencies": latencies,
        }
