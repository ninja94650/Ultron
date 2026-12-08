"""Lightweight local Holographic Web Command Center (stdlib HTTP + CSS/Canvas, zero WebGL required).

Serves an Iron Man J.A.R.V.I.S.-inspired holographic UI over localhost using live
ULTRON telemetry callbacks, with full keyboard navigation, reduced-motion support,
and Guardian Core Emergency Stop / Privacy Shutdown controls.
"""

from __future__ import annotations

import json
import ipaddress
import math
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

_HOLO_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ULTRON // Holographic Command Center</title>
<style>
  :root {
    --bg: #040914; --panel: rgba(10, 22, 42, 0.78); --border: rgba(0, 240, 255, 0.28);
    --cyan: #00f0ff; --ice: #7dd3fc; --teal: #14b8a6; --violet: #a78bfa;
    --amber: #f59e0b; --red: #ef4444; --green: #22c55e; --fg: #e2e8f0; --muted: #64748b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: 'Segoe UI', system-ui, sans-serif; background: radial-gradient(circle at 50% 30%, #0b1b36, var(--bg) 70%);
    color: var(--fg); min-height: 100vh; display: grid; grid-template-columns: 220px 1fr; grid-template-rows: 52px 1fr;
    background-image: linear-gradient(rgba(0,240,255,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(0,240,255,0.03) 1px, transparent 1px);
    background-size: 28px 28px;
  }
  header {
    grid-column: 1 / -1; display: flex; align-items: center; justify-content: space-between;
    padding: 0 16px; border-bottom: 1px solid var(--border); background: rgba(4, 9, 20, 0.9);
  }
  .brand { letter-spacing: 0.24em; color: var(--cyan); font-weight: 700; font-size: 14px; }
  .guardian { display: flex; gap: 8px; align-items: center; font-size: 12px; }
  .pill { padding: 3px 9px; border: 1px solid var(--border); border-radius: 999px; background: var(--panel); }
  .btn-danger { background: rgba(239,68,68,0.2); border: 1px solid var(--red); color: #fecaca; padding: 5px 10px; border-radius: 6px; cursor: pointer; font-weight: 600; }
  .btn-warn { background: rgba(245,158,11,0.16); border: 1px solid var(--amber); color: #fde68a; padding: 5px 10px; border-radius: 6px; cursor: pointer; }
  nav { border-right: 1px solid var(--border); padding: 12px; display: flex; flex-direction: column; gap: 6px; background: rgba(4,9,20,0.65); }
  nav button {
    text-align: left; background: transparent; border: 1px solid transparent; color: var(--ice);
    padding: 8px 10px; border-radius: 6px; cursor: pointer; font-size: 13px;
  }
  nav button[aria-current="page"], nav button:hover { border-color: var(--border); background: var(--panel); color: var(--cyan); }
  main { padding: 16px; display: grid; grid-template-columns: 320px 1fr; gap: 16px; align-items: start; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; backdrop-filter: blur(8px); }
  .card h2 { margin: 0 0 10px; font-size: 13px; letter-spacing: 0.12em; color: var(--cyan); text-transform: uppercase; }
  canvas { width: 100%; height: 260px; display: block; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
  .metric { font-family: Consolas, monospace; font-size: 20px; color: var(--ice); }
  .sub { font-size: 12px; color: var(--muted); }
  @media (max-width: 860px) { body { grid-template-columns: 1fr; } nav { flex-direction: row; overflow-x: auto; } main { grid-template-columns: 1fr; } }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
</style>
</head>
<body>
<header>
  <div class="brand">U L T R O N // GUARDIAN HOLOGRAM</div>
  <div class="guardian">
    <span class="pill" id="state-pill">STATE: IDLE</span>
    <span class="pill" id="sec-pill">GUARDIAN: ACTIVE</span>
    <button class="btn-warn" onclick="postAction('privacy')">Privacy Shutdown</button>
    <button class="btn-danger" onclick="postAction('emergency_stop')">EMERGENCY STOP</button>
  </div>
</header>
<nav aria-label="Command Views">
  <button aria-current="page" onclick="showView('home', this)">1. Command Center</button>
  <button onclick="showView('voice', this)">2. Conversation &amp; Voice</button>
  <button onclick="showView('agents', this)">3. Agent Command</button>
  <button onclick="showView('tasks', this)">4. Task Monitor</button>
  <button onclick="showView('memory', this)">5. Memory Explorer</button>
  <button onclick="showView('workspace', this)">6. Coding Workspace</button>
  <button onclick="showView('vision', this)">7. Vision &amp; Control</button>
  <button onclick="showView('guardian', this)">8. Guardian Security</button>
  <button onclick="showView('diag', this)">9. System Diagnostics</button>
  <button onclick="showView('settings', this)">10. Settings</button>
</nav>
<main>
  <section class="card" aria-label="Holographic Core">
    <h2>Intelligence Core</h2>
    <canvas id="core" width="300" height="260"></canvas>
    <div class="sub" id="core-meta">Telemetry live</div>
  </section>
  <section class="grid" id="panels"></section>
</main>
<script>
const COLORS = { idle:'#00f0ff', listening:'#22c55e', thinking:'#a78bfa', planning:'#a78bfa', executing:'#14b8a6', speaking:'#00f0ff', warning:'#f59e0b', critical:'#ef4444', alert:'#ef4444' };
let telemetry = { state: 'idle', cpu_percent: null, ram_percent: null, disk_free_gb: null, active_tasks: 0, loaded_models: 0, mic_muted: false, sentinel: true };
let activeView = 'home';
const apiToken = __ULTRON_API_TOKEN__;
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
let phase = 0;

function showView(v, btn) {
  activeView = v;
  document.querySelectorAll('nav button').forEach(b => b.removeAttribute('aria-current'));
  btn.setAttribute('aria-current', 'page');
  renderPanels();
}

function renderPanels() {
  const el = document.getElementById('panels');
  const fmt = (v, u='') => (v === null || v === undefined) ? 'N/A' : `${v}${u}`;
  el.innerHTML = `
    <div class="card"><h2>System Telemetry</h2><div class="metric">CPU ${fmt(telemetry.cpu_percent, '%')}</div><div class="sub">RAM ${fmt(telemetry.ram_percent, '%')} | Disk Free ${fmt(telemetry.disk_free_gb, ' GB')}</div></div>
    <div class="card"><h2>Task &amp; Model Queue</h2><div class="metric">${telemetry.active_tasks ?? 0} Active</div><div class="sub">Loaded Models: ${telemetry.loaded_models ?? 0} | View: ${activeView.toUpperCase()}</div></div>
    <div class="card"><h2>Voice &amp; Privacy</h2><div class="metric">${telemetry.mic_muted ? 'MIC MUTED' : 'MIC READY'}</div><div class="sub">Sentinel: ${telemetry.sentinel ? 'ARMED' : 'PAUSED'}</div></div>
    <div class="card"><h2>Guardian Core</h2><div class="metric">PROTECTED</div><div class="sub">Untrusted content requires explicit confirmation.</div></div>
  `;
}

async function poll() {
  try {
    const r = await fetch('/api/telemetry', { headers: {'X-Ultron-Token': apiToken} });
    if (r.ok) telemetry = await r.json();
    document.getElementById('state-pill').textContent = 'STATE: ' + (telemetry.state || 'idle').toUpperCase();
    renderPanels();
  } catch (_) {}
}

async function postAction(action) {
  await fetch('/api/action', { method: 'POST', headers: {'Content-Type': 'application/json', 'X-Ultron-Token': apiToken}, body: JSON.stringify({action}) });
  poll();
}

function drawCore() {
  const c = document.getElementById('core');
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  const cx = c.width / 2, cy = c.height / 2, col = COLORS[telemetry.state] || '#00f0ff';
  if (!reduced) phase += 0.03;
  [44, 66, 88].forEach((r, i) => {
    ctx.beginPath();
    ctx.strokeStyle = col;
    ctx.globalAlpha = 0.28 + i * 0.15;
    ctx.lineWidth = 1.5;
    ctx.arc(cx, cy, r, phase * (i % 2 ? 1 : -1), phase * (i % 2 ? 1 : -1) + Math.PI * 1.4);
    ctx.stroke();
  });
  ctx.globalAlpha = 0.85;
  ctx.beginPath();
  ctx.fillStyle = col;
  ctx.arc(cx, cy, 24 + (reduced ? 0 : 3 * Math.sin(phase * 2)), 0, Math.PI * 2);
  ctx.fill();
  ctx.globalAlpha = 1;
  if (!reduced) requestAnimationFrame(drawCore);
}

poll();
setInterval(poll, 2000);
drawCore();
</script>
</body>
</html>
"""


def _public_telemetry(raw: dict[str, Any]) -> dict[str, Any]:
    """Return only bounded primitive telemetry safe to render in the browser UI."""
    states = {"idle", "listening", "thinking", "planning", "executing", "speaking", "warning", "critical", "alert"}
    state = raw.get("state")
    result: dict[str, Any] = {"state": state if isinstance(state, str) and state in states else "idle"}
    bounds = {"cpu_percent": (0.0, 100.0), "ram_percent": (0.0, 100.0), "disk_free_gb": (0.0, 10**9)}
    for key, (low, high) in bounds.items():
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                numeric = float(value)
            except (OverflowError, ValueError):
                continue
            if math.isfinite(numeric) and low <= numeric <= high:
                result[key] = numeric
    for key in ("active_tasks", "loaded_models"):
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 1_000_000:
            result[key] = value
    for key in ("mic_muted", "sentinel"):
        value = raw.get(key)
        if isinstance(value, bool):
            result[key] = value
    return result


class HolographicWebServer:
    """Loopback-only HTTP server for the HTML5/Canvas Holographic Command Center."""

    def __init__(
        self,
        get_telemetry: Callable[[], dict[str, Any]],
        on_action: Callable[[str], dict[str, Any]] | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        try:
            bind_ip = ipaddress.ip_address(host)
        except ValueError as exc:
            raise ValueError("HolographicWebServer host must be a numeric IPv4 loopback address.") from exc
        if bind_ip.version != 4 or not bind_ip.is_loopback:
            raise ValueError("HolographicWebServer only supports IPv4 loopback addresses; LAN exposure is disabled.")
        self.get_telemetry = get_telemetry
        self.on_action = on_action
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.host = host
        self.port = port
        self._pair_token = secrets.token_urlsafe(16)

    def pairing_info(self) -> dict[str, Any]:
        return {
            "url": f"http://{self.host}:{self.port}/",
            "token": self._pair_token,
        }

    def start(self) -> int:
        if self._server is not None:
            return self.port
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def setup(self) -> None:
                super().setup()
                self.connection.settimeout(5)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send(self, status: int, content_type: str, body: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                    "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                )
                self.end_headers()
                self.wfile.write(body)

            def _expected_host(self) -> str:
                host = f"[{parent.host}]" if ":" in parent.host else parent.host
                return f"{host}:{parent.port}"

            def _same_origin(self) -> bool:
                expected_host = self._expected_host()
                origin = self.headers.get("Origin", "")
                return self.headers.get("Host", "").lower() == expected_host.lower() and (
                    not origin or origin == f"http://{expected_host}"
                )

            def _authorized_api_request(self, require_origin: bool = False) -> bool:
                origin = self.headers.get("Origin", "")
                return (
                    self._same_origin()
                    and (not require_origin or origin == f"http://{self._expected_host()}")
                    and secrets.compare_digest(self.headers.get("X-Ultron-Token", ""), parent._pair_token)
                )

            def _send_error(self, status: int, message: str) -> None:
                self._send(status, "application/json; charset=utf-8", json.dumps({"error": message}).encode("utf-8"))

            def do_GET(self) -> None:  # noqa: N802
                if not self._same_origin():
                    self._send_error(421, "Invalid local host or origin.")
                    return
                path = self.path.split("?", 1)[0]
                if path == "/api/telemetry":
                    if not self._authorized_api_request():
                        self._send_error(403, "Permission denied.")
                        return
                    payload = json.dumps(_public_telemetry(parent.get_telemetry())).encode("utf-8")
                    self._send(200, "application/json; charset=utf-8", payload)
                    return
                if path == "/api/pair":
                    payload = json.dumps(parent.pairing_info()).encode("utf-8")
                    self._send(200, "application/json; charset=utf-8", payload)
                    return
                if path != "/":
                    self._send_error(404, "Not found.")
                    return
                body = _HOLO_HTML.replace("__ULTRON_API_TOKEN__", json.dumps(parent._pair_token)).encode("utf-8")
                self._send(200, "text/html; charset=utf-8", body)

            def do_POST(self) -> None:  # noqa: N802
                if not self._same_origin():
                    self._send_error(421, "Invalid local host or origin.")
                    return
                if self.path.split("?", 1)[0] != "/api/action":
                    self._send_error(404, "Not found.")
                    return
                if not self._authorized_api_request(require_origin=True):
                    self._send_error(403, "Permission denied.")
                    return
                if self.headers.get_content_type() != "application/json":
                    self._send_error(415, "Expected application/json.")
                    return
                try:
                    length = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    length = -1
                if length < 0 or length > 4096:
                    self._send_error(413, "Invalid request size.")
                    return
                try:
                    data = json.loads(self.rfile.read(length).decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_error(400, "Invalid JSON.")
                    return
                action = data.get("action") if isinstance(data, dict) else None
                if action not in {"privacy", "emergency_stop"}:
                    self._send_error(400, "Unknown action.")
                    return
                res = parent.on_action(action) if parent.on_action else {"ok": False}
                payload = json.dumps(res).encode("utf-8")
                self._send(200, "application/json; charset=utf-8", payload)

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, name="ultron-holo-web", daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
