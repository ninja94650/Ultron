"""ULTRON Sentinel: proactive workstation monitoring (the "sir, you may want to look at this" layer).

Watches CPU, RAM, disk, battery and newly opened *listening network ports* (a handy tripwire on a
security workstation). Evaluation is a pure function of a sample, so it is easy to test; sampling uses
``psutil`` when installed and degrades gracefully otherwise.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]


import logging

log = logging.getLogger(__name__)


@dataclass
class Alert:
    key: str
    message: str
    severity: str = "warning"  # info | warning | critical


@dataclass
class Sample:
    cpu_percent: float = 0.0
    mem_percent: float = 0.0
    disk_percent: float = 0.0
    battery_percent: float | None = None
    battery_plugged: bool | None = None
    listening_ports: dict[int, str] = field(default_factory=dict)  # port -> process name ("?" if unknown)
    ports_available: bool = False


def take_sample() -> Sample:
    if psutil is None:
        return Sample()
    sample = Sample(
        cpu_percent=float(psutil.cpu_percent(interval=None)),
        mem_percent=float(psutil.virtual_memory().percent),
    )
    try:
        anchor = os.path.abspath(os.sep)
        sample.disk_percent = float(psutil.disk_usage(anchor).percent)
    except Exception:
        pass
    try:
        battery = psutil.sensors_battery()
        if battery is not None:
            sample.battery_percent = float(battery.percent)
            sample.battery_plugged = bool(battery.power_plugged)
    except Exception:
        pass
    try:
        ports: dict[int, str] = {}
        for conn in psutil.net_connections(kind="inet"):
            if conn.status != psutil.CONN_LISTEN or not conn.laddr:
                continue
            name = "?"
            if conn.pid:
                try:
                    name = psutil.Process(conn.pid).name()
                except Exception:
                    pass
            ports[int(conn.laddr.port)] = name
        sample.listening_ports = ports
        sample.ports_available = True
    except Exception:  # AccessDenied on macOS without root, etc.
        sample.ports_available = False
    return sample


def describe_status(sample: Sample, uptime_sec: float | None = None) -> str:
    parts = [
        f"CPU at {sample.cpu_percent:.0f} percent",
        f"memory at {sample.mem_percent:.0f} percent",
        f"disk at {sample.disk_percent:.0f} percent",
    ]
    if sample.battery_percent is not None:
        state = "charging" if sample.battery_plugged else "on battery"
        parts.append(f"battery at {sample.battery_percent:.0f} percent, {state}")
    text = ", ".join(parts) + "."
    if uptime_sec is not None and uptime_sec > 0:
        hours = uptime_sec / 3600
        text += f" The machine has been up {hours:.1f} hours." if hours >= 1 else f" Uptime is {uptime_sec / 60:.0f} minutes."
    return text


class Sentinel:
    def __init__(
        self,
        on_alert: Callable[[Alert], None],
        interval_sec: float | None = None,
        sampler: Callable[[], Sample] = take_sample,
    ) -> None:
        self.on_alert = on_alert
        self.interval = interval_sec or float(os.getenv("SENTINEL_INTERVAL_SEC", "30"))
        self._sampler = sampler
        self.cpu_limit = float(os.getenv("SENTINEL_CPU_PERCENT", "92"))
        self.mem_limit = float(os.getenv("SENTINEL_MEM_PERCENT", "92"))
        self.disk_limit = float(os.getenv("SENTINEL_DISK_PERCENT", "93"))
        self.battery_limit = float(os.getenv("SENTINEL_BATTERY_PERCENT", "20"))
        self.cooldown = float(os.getenv("SENTINEL_COOLDOWN_SEC", "900"))
        self.cpu_strikes_needed = 3  # sustained, not a spike
        self.port_allowlist = {
            int(p) for p in os.getenv("ULTRON_PORT_ALLOWLIST", "").replace(" ", "").split(",") if p.isdigit()
        }

        self._cpu_strikes = 0
        self._known_ports: dict[int, str] | None = None
        self._last_alert: dict[str, float] = {}
        self._started_at = time.time()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._enabled = threading.Event()
        self._enabled.set()
        self.last_sample: Sample | None = None

    # ------------------------------------------------------------ evaluation --
    def evaluate(self, sample: Sample, now: float | None = None) -> list[Alert]:
        """Pure-ish decision logic (keeps per-key cooldowns and CPU/port state)."""
        now = time.monotonic() if now is None else now
        raw: list[Alert] = []

        if sample.cpu_percent >= self.cpu_limit:
            self._cpu_strikes += 1
            if self._cpu_strikes >= self.cpu_strikes_needed:
                raw.append(Alert("cpu", f"CPU has been pinned at {sample.cpu_percent:.0f} percent for a while.", "warning"))
        else:
            self._cpu_strikes = 0

        if sample.mem_percent >= self.mem_limit:
            raw.append(Alert("mem", f"Memory usage is at {sample.mem_percent:.0f} percent. Something is hungry.", "warning"))
        if sample.disk_percent >= self.disk_limit:
            raw.append(Alert("disk", f"The system disk is {sample.disk_percent:.0f} percent full.", "warning"))
        if (
            sample.battery_percent is not None
            and sample.battery_plugged is False
            and sample.battery_percent <= self.battery_limit
        ):
            raw.append(Alert("battery", f"Battery is at {sample.battery_percent:.0f} percent and not charging.", "critical"))

        if sample.ports_available:
            if self._known_ports is None:
                self._known_ports = dict(sample.listening_ports)  # first sample = baseline
            else:
                for port, proc in sample.listening_ports.items():
                    if port not in self._known_ports and port not in self.port_allowlist:
                        who = f" by {proc}" if proc and proc != "?" else ""
                        raw.append(
                            Alert(f"port:{port}", f"A new service is listening on port {port}{who}. Was that you?", "warning")
                        )
                self._known_ports = dict(sample.listening_ports)

        out: list[Alert] = []
        for alert in raw:
            last = self._last_alert.get(alert.key)
            if last is not None and (now - last) < self.cooldown:
                continue
            self._last_alert[alert.key] = now
            out.append(alert)
        return out

    # --------------------------------------------------------------- control --
    @property
    def enabled(self) -> bool:
        return self._enabled.is_set()

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self._enabled.set()
        else:
            self._enabled.clear()

    def uptime_sec(self) -> float:
        if psutil is not None:
            try:
                return time.time() - psutil.boot_time()
            except Exception:
                pass
        return time.time() - self._started_at

    def snapshot(self) -> Sample:
        sample = self._sampler()
        self.last_sample = sample
        return sample

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        if psutil is not None:
            psutil.cpu_percent(interval=None)  # prime the counter

        def _run() -> None:
            while not self._stop.wait(self.interval):
                if not self._enabled.is_set():
                    continue
                try:
                    for alert in self.evaluate(self.snapshot()):
                        self.on_alert(alert)
                except Exception as exc:
                    log.warning(f"[Sentinel] check failed: {exc}")

        self._thread = threading.Thread(target=_run, name="ultron-sentinel", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def listening_report(self) -> str:
        sample = self.snapshot()
        if not sample.ports_available:
            return "I do not have permission to enumerate network connections on this machine."
        if not sample.listening_ports:
            return "Nothing is listening on the network at the moment."
        items = sorted(sample.listening_ports.items())
        shown = ", ".join(f"{port} ({proc})" if proc != "?" else str(port) for port, proc in items[:12])
        extra = f" and {len(items) - 12} more" if len(items) > 12 else ""
        return f"{len(items)} listening ports: {shown}{extra}."
