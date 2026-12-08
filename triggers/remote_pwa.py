"""Private, encrypted Remote PWA Server for ULTRON (PC-to-phone control).

Provides:
- HTTPS (TLS) transport using a locally generated self-signed certificate (or user-provided cert/key).
- Short-lived, single-use, rate-limited pairing codes to pair a phone without exposing tokens in HTML.
- Per-device bearer tokens (stored as SHA-256 hashes on disk) with immediate Disconnect / revocation.
- Phone-installable Progressive Web App (manifest, service worker, icons, mobile-first HUD).
- Remote chat, one-shot task approvals (Approve/Deny), bounded system status, and Privacy/Emergency Stop.
- Strict Permissions-Policy blocking microphone, camera, and screen capture in the browser.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import ipaddress
import json
import logging
import math
import os
import secrets
import shutil
import socket
import ssl
import subprocess
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from core.config import data_dir

log = logging.getLogger(__name__)

_PAIR_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
_MAX_PAIR_ATTEMPTS = 5
_MAX_CHAT_CHARS = 2000
_MAX_MESSAGES = 50


def _detect_local_ips() -> list[str]:
    """Return non-loopback local IPv4 addresses for TLS SANs and pairing display."""
    ips: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            addr = info[4][0]
            try:
                ip_obj = ipaddress.ip_address(addr)
            except ValueError:
                continue
            if not ip_obj.is_loopback and not ip_obj.is_link_local and addr not in ips:
                ips.append(addr)
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            addr = sock.getsockname()[0]
            if addr and not addr.startswith("127.") and addr not in ips:
                ips.append(addr)
    except OSError:
        pass
    return ips


def _find_openssl() -> str | None:
    found = shutil.which("openssl")
    if found:
        return found
    for candidate in (
        r"C:\Program Files\Git\usr\bin\openssl.exe",
        r"C:\Program Files\Git\mingw64\bin\openssl.exe",
        r"C:\Program Files\OpenSSL-Win64\bin\openssl.exe",
    ):
        if Path(candidate).is_file():
            return candidate
    return None


def ensure_tls_certificate(cert_dir: Path, san_ips: list[str] | None = None) -> tuple[Path, Path]:
    """Ensure a local self-signed TLS certificate and private key exist in ``cert_dir``."""
    env_cert = os.getenv("ULTRON_REMOTE_CERT", "").strip()
    env_key = os.getenv("ULTRON_REMOTE_KEY", "").strip()
    if env_cert and env_key:
        cert_p = Path(env_cert).expanduser()
        key_p = Path(env_key).expanduser()
        if not cert_p.is_file() or not key_p.is_file():
            raise FileNotFoundError(f"Configured TLS cert/key not found: {cert_p}, {key_p}")
        return cert_p, key_p

    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path = cert_dir / "ultron-remote.crt"
    key_path = cert_dir / "ultron-remote.key"
    if cert_path.is_file() and key_path.is_file():
        return cert_path, key_path

    openssl_bin = _find_openssl()
    if not openssl_bin:
        raise RuntimeError(
            "OpenSSL was not found to generate a local HTTPS certificate. "
            "Install OpenSSL / Git for Windows, or set ULTRON_REMOTE_CERT and ULTRON_REMOTE_KEY."
        )

    ips = ["127.0.0.1"]
    for ip in san_ips or _detect_local_ips():
        if ip not in ips:
            ips.append(ip)
    san_entries = ["DNS:localhost", *[f"IP:{ip}" for ip in ips]]
    ext_cfg = cert_dir / "openssl-san.cnf"
    ext_cfg.write_text(
        "[req]\n"
        "distinguished_name = req_distinguished_name\n"
        "x509_extensions = v3_req\n"
        "prompt = no\n"
        "[req_distinguished_name]\n"
        "CN = ULTRON Local Remote\n"
        "[v3_req]\n"
        "keyUsage = critical, digitalSignature, keyEncipherment\n"
        "extendedKeyUsage = serverAuth\n"
        f"subjectAltName = {','.join(san_entries)}\n",
        encoding="utf-8",
    )

    cmd = [
        openssl_bin,
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-sha256",
        "-days",
        "825",
        "-nodes",
        "-keyout",
        str(key_path),
        "-out",
        str(cert_path),
        "-config",
        str(ext_cfg),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
    try:
        ext_cfg.unlink(missing_ok=True)
    except OSError:
        pass
    if res.returncode != 0 or not cert_path.is_file() or not key_path.is_file():
        raise RuntimeError(f"Failed to generate TLS certificate: {res.stderr.strip()}")
    return cert_path, key_path


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class RemoteDeviceStore:
    """Persists paired phone device records using SHA-256 hashed bearer tokens."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._devices: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            self._devices = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._devices = {
                    k: v for k, v in raw.items()
                    if isinstance(k, str) and isinstance(v, dict) and isinstance(v.get("token_hash"), str)
                }
        except (OSError, json.JSONDecodeError):
            self._devices = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._devices, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def add_device(self, device_name: str) -> tuple[str, str]:
        device_id = secrets.token_hex(8)
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        clean_name = (device_name or "Paired Phone").strip()[:48] or "Paired Phone"
        with self._lock:
            self._devices[device_id] = {
                "device_id": device_id,
                "device_name": clean_name,
                "token_hash": _hash_token(token),
                "paired_at": now,
                "last_seen_at": now,
            }
            self._save()
        return device_id, token

    def verify(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        candidate_hash = _hash_token(token)
        with self._lock:
            for dev_id, rec in self._devices.items():
                if hmac.compare_digest(rec.get("token_hash", ""), candidate_hash):
                    rec["last_seen_at"] = int(time.time())
                    return {"device_id": dev_id, "device_name": rec.get("device_name", "Phone")}
        return None

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            removed = self._devices.pop(device_id, None) is not None
            if removed:
                self._save()
            return removed

    def revoke_all(self) -> int:
        with self._lock:
            count = len(self._devices)
            if count:
                self._devices.clear()
                self._save()
            return count

    def count(self) -> int:
        with self._lock:
            return len(self._devices)


def _public_telemetry(raw: dict[str, Any]) -> dict[str, Any]:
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
                result[key] = round(numeric, 1)
    for key in ("active_tasks", "loaded_models"):
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 1_000_000:
            result[key] = value
    for key in ("mic_muted", "sentinel"):
        value = raw.get(key)
        if isinstance(value, bool):
            result[key] = value
    return result


def _render_icon_png(size: int) -> bytes | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    img = Image.new("RGBA", (size, size), (4, 9, 20, 255))
    draw = ImageDraw.Draw(img)
    pad = max(4, size // 10)
    draw.ellipse((pad, pad, size - pad, size - pad), outline=(0, 240, 255, 255), width=max(2, size // 18))
    mid = size // 2
    r = size // 4
    draw.polygon([(mid, mid - r), (mid + r, mid), (mid, mid + r), (mid - r, mid)], fill=(56, 189, 248, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 192">'
    '<rect width="192" height="192" rx="36" fill="#040914"/>'
    '<circle cx="96" cy="96" r="72" fill="none" stroke="#00f0ff" stroke-width="8"/>'
    '<polygon points="96,42 150,96 96,150 42,96" fill="#38bdf8" opacity="0.9"/>'
    '<circle cx="96" cy="96" r="18" fill="#040914" stroke="#00f0ff" stroke-width="4"/>'
    "</svg>"
)

_MANIFEST_JSON = json.dumps(
    {
        "name": "ULTRON Private Remote",
        "short_name": "ULTRON",
        "description": "Private, encrypted remote control, chat, and task approvals for your PC ULTRON assistant.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#040914",
        "theme_color": "#040914",
        "icons": [
            {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"},
            {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
    }
)

_SW_JS = """self.addEventListener('install', (e) => { self.skipWaiting(); });
self.addEventListener('activate', (e) => { e.waitUntil(self.clients.claim()); });
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (url.pathname.startsWith('/api/')) return;
  e.respondWith(fetch(e.request).catch(() => new Response('ULTRON PC is offline or unreachable.', { status: 503, headers: { 'Content-Type': 'text/plain' } })));
});
"""

_PWA_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#040914">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/icon-192.png">
<title>ULTRON // Private Remote</title>
<style>
  :root {
    --bg: #040914; --panel: rgba(10, 22, 42, 0.88); --border: rgba(0, 240, 255, 0.28);
    --cyan: #00f0ff; --ice: #7dd3fc; --teal: #14b8a6; --amber: #f59e0b;
    --red: #ef4444; --green: #22c55e; --fg: #e2e8f0; --muted: #94a3b8;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
    background: radial-gradient(circle at 50% 0%, #0b1b36, var(--bg) 70%);
    color: var(--fg); min-height: 100dvh; display: flex; flex-direction: column;
    padding-bottom: env(safe-area-inset-bottom);
  }
  header {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 12px 14px; border-bottom: 1px solid var(--border); background: rgba(4,9,20,0.94);
    position: sticky; top: 0; z-index: 10;
  }
  .brand { letter-spacing: 0.16em; color: var(--cyan); font-weight: 700; font-size: 13px; }
  .pills { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .pill { font-size: 11px; padding: 3px 8px; border: 1px solid var(--border); border-radius: 999px; background: var(--panel); }
  .container { width: 100%; max-width: 720px; margin: 0 auto; padding: 14px; flex: 1; display: flex; flex-direction: column; gap: 12px; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px; }
  .card h2 { margin: 0 0 8px; font-size: 12px; letter-spacing: 0.12em; color: var(--cyan); text-transform: uppercase; }
  .hidden { display: none !important; }
  input, button { font: inherit; }
  input[type="text"], input[type="password"] {
    width: 100%; padding: 11px 12px; border-radius: 8px; border: 1px solid var(--border);
    background: rgba(4,9,20,0.85); color: var(--fg); font-size: 15px;
  }
  .row { display: flex; gap: 8px; align-items: center; }
  .btn {
    padding: 10px 14px; border-radius: 8px; border: 1px solid var(--border);
    background: rgba(0, 240, 255, 0.14); color: var(--cyan); font-weight: 600; cursor: pointer;
  }
  .btn-ok { background: rgba(34, 197, 94, 0.18); border-color: var(--green); color: #bbf7d0; }
  .btn-warn { background: rgba(245, 158, 11, 0.16); border-color: var(--amber); color: #fde68a; }
  .btn-danger { background: rgba(239, 68, 68, 0.2); border-color: var(--red); color: #fecaca; }
  .btn-sm { padding: 6px 10px; font-size: 12px; }
  .approval-box { border-color: var(--amber); background: rgba(245, 158, 11, 0.12); }
  .chat-log {
    height: 300px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px;
    padding: 8px; border-radius: 8px; background: rgba(4,9,20,0.6); border: 1px solid rgba(0,240,255,0.14);
    margin-bottom: 10px;
  }
  .msg { padding: 8px 10px; border-radius: 8px; font-size: 14px; line-height: 1.4; white-space: pre-wrap; word-break: break-word; }
  .msg.user { align-self: flex-end; background: rgba(0, 240, 255, 0.16); border: 1px solid rgba(0,240,255,0.3); max-width: 85%; }
  .msg.ultron { align-self: flex-start; background: rgba(20, 184, 166, 0.14); border: 1px solid rgba(20,184,166,0.3); max-width: 88%; }
  .msg.system, .msg.alert { align-self: center; background: rgba(148, 163, 184, 0.12); color: var(--ice); font-size: 12px; max-width: 95%; }
  .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; text-align: center; }
  .stat-val { font-family: ui-monospace, Consolas, monospace; font-size: 18px; color: var(--ice); }
  .sub { font-size: 12px; color: var(--muted); }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
</style>
</head>
<body>
<header>
  <div class="brand">ULTRON REMOTE</div>
  <div class="pills">
    <span class="pill" id="conn-pill">LOCKED</span>
    <span class="pill" id="state-pill">IDLE</span>
    <button class="btn btn-danger btn-sm hidden" id="disconnect-btn" onclick="disconnectDevice()">Disconnect</button>
  </div>
</header>

<main class="container">
  <section class="card" id="pair-view">
    <h2>Pair This Phone With Your PC</h2>
    <p class="sub">Enter the one-time pairing code shown on your PC's ULTRON Tray / HUD. Your PC must be running and reachable on your private network or VPN.</p>
    <div style="display:flex; flex-direction:column; gap:10px; margin-top:10px;">
      <input type="text" id="pair-code" placeholder="Pairing code (e.g. ABCD-1234)" autocomplete="one-time-code" autocapitalize="characters">
      <input type="text" id="device-name" placeholder="Device name (e.g. My Phone)" maxlength="48">
      <button class="btn" onclick="claimPairing()">Pair Device</button>
      <div class="sub" id="pair-err" style="color:#fca5a5;"></div>
    </div>
  </section>

  <section class="hidden" id="app-view" style="display:flex; flex-direction:column; gap:12px;">
    <div class="card approval-box hidden" id="approval-card">
      <h2>Approval Required</h2>
      <p id="approval-text" style="margin:0 0 10px; font-size:14px;"></p>
      <div class="row">
        <button class="btn btn-ok" style="flex:1;" onclick="sendApproval('approve')">Approve</button>
        <button class="btn btn-danger" style="flex:1;" onclick="sendApproval('deny')">Deny</button>
      </div>
    </div>

    <div class="card">
      <h2>Remote Chat</h2>
      <div class="chat-log" id="chat-log"></div>
      <form class="row" onsubmit="event.preventDefault(); sendChat();">
        <input type="text" id="chat-input" placeholder="Message ULTRON..." maxlength="2000" style="flex:1;">
        <button class="btn" type="submit">Send</button>
      </form>
    </div>

    <div class="card">
      <h2>PC Status &amp; Safety Controls</h2>
      <div class="stats" style="margin-bottom:10px;">
        <div><div class="stat-val" id="cpu-val">--</div><div class="sub">CPU</div></div>
        <div><div class="stat-val" id="ram-val">--</div><div class="sub">RAM</div></div>
        <div><div class="stat-val" id="disk-val">--</div><div class="sub">Disk Free</div></div>
      </div>
      <div class="sub" id="meta-line" style="margin-bottom:10px;">Mic: -- | Sentinel: -- | Active tasks: 0</div>
      <div class="row" style="flex-wrap:wrap;">
        <button class="btn btn-warn" style="flex:1;" onclick="postAction('privacy')">Privacy Shutdown</button>
        <button class="btn btn-danger" style="flex:1;" onclick="postAction('emergency_stop')">Emergency Stop</button>
      </div>
      <p class="sub" style="margin:10px 0 0;">Privacy: Automatic microphone and screen sharing are disabled for remote access.</p>
    </div>
  </section>
</main>

<script>
const TOKEN_KEY = 'ultron_remote_token';
let token = localStorage.getItem(TOKEN_KEY) || '';
let pollTimer = null;

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}

if (location.hash.startsWith('#pair=')) {
  const code = decodeURIComponent(location.hash.slice(6)).trim();
  if (code) document.getElementById('pair-code').value = code;
  history.replaceState(null, '', location.pathname);
}

function setConnected(ok, deviceName) {
  document.getElementById('pair-view').classList.toggle('hidden', ok);
  document.getElementById('app-view').classList.toggle('hidden', !ok);
  document.getElementById('disconnect-btn').classList.toggle('hidden', !ok);
  document.getElementById('conn-pill').textContent = ok ? ('PAIRED: ' + (deviceName || 'PHONE')) : 'LOCKED';
}

async function claimPairing() {
  const code = document.getElementById('pair-code').value.trim();
  const deviceName = document.getElementById('device-name').value.trim() || 'Phone PWA';
  const errEl = document.getElementById('pair-err');
  errEl.textContent = '';
  try {
    const r = await fetch('/api/pair/claim', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, device_name: deviceName })
    });
    const data = await r.json();
    if (!r.ok) { errEl.textContent = data.error || 'Pairing failed.'; return; }
    token = data.token;
    localStorage.setItem(TOKEN_KEY, token);
    setConnected(true, data.device_name);
    startPolling();
  } catch (e) {
    errEl.textContent = 'PC unreachable. Ensure ULTRON is running and reachable.';
  }
}

async function refreshStatus() {
  if (!token) { setConnected(false); return; }
  try {
    const r = await fetch('/api/status', { headers: { 'Authorization': 'Bearer ' + token } });
    if (r.status === 401 || r.status === 403) {
      localStorage.removeItem(TOKEN_KEY);
      token = '';
      stopPolling();
      setConnected(false);
      return;
    }
    if (!r.ok) return;
    const data = await r.json();
    setConnected(true, data.device_name);
    const t = data.telemetry || {};
    document.getElementById('state-pill').textContent = (t.state || 'idle').toUpperCase();
    document.getElementById('cpu-val').textContent = t.cpu_percent != null ? t.cpu_percent + '%' : 'N/A';
    document.getElementById('ram-val').textContent = t.ram_percent != null ? t.ram_percent + '%' : 'N/A';
    document.getElementById('disk-val').textContent = t.disk_free_gb != null ? t.disk_free_gb + ' GB' : 'N/A';
    document.getElementById('meta-line').textContent =
      `Mic: ${t.mic_muted ? 'MUTED' : 'READY'} | Sentinel: ${t.sentinel ? 'ARMED' : 'PAUSED'} | Active tasks: ${t.active_tasks ?? 0}`;

    const appCard = document.getElementById('approval-card');
    if (data.pending_approval) {
      document.getElementById('approval-text').textContent = data.pending_approval;
      appCard.classList.remove('hidden');
    } else {
      appCard.classList.add('hidden');
    }

    const logEl = document.getElementById('chat-log');
    const atBottom = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 40;
    logEl.innerHTML = '';
    (data.messages || []).forEach(m => {
      const div = document.createElement('div');
      div.className = 'msg ' + (m.role || 'system');
      div.textContent = m.text || '';
      logEl.appendChild(div);
    });
    if (atBottom) logEl.scrollTop = logEl.scrollHeight;
  } catch (_) {
    document.getElementById('conn-pill').textContent = 'PC OFFLINE';
  }
}

async function sendChat() {
  const input = document.getElementById('chat-input');
  const text = input.value.trim();
  if (!text || !token) return;
  input.value = '';
  await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
    body: JSON.stringify({ text })
  });
  refreshStatus();
}

async function sendApproval(decision) {
  if (!token) return;
  await fetch('/api/approve', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
    body: JSON.stringify({ decision })
  });
  refreshStatus();
}

async function postAction(action) {
  if (!token) return;
  await fetch('/api/action', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
    body: JSON.stringify({ action })
  });
  refreshStatus();
}

async function disconnectDevice() {
  if (token) {
    try {
      await fetch('/api/disconnect', { method: 'POST', headers: { 'Authorization': 'Bearer ' + token } });
    } catch (_) {}
  }
  localStorage.removeItem(TOKEN_KEY);
  token = '';
  stopPolling();
  setConnected(false);
}

function startPolling() {
  stopPolling();
  refreshStatus();
  pollTimer = setInterval(refreshStatus, 2000);
}
function stopPolling() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
}

if (token) startPolling(); else setConnected(false);
</script>
</body>
</html>
"""


class RemotePWAServer:
    """Encrypted, authenticated Remote PWA server for PC-to-phone ULTRON control."""

    def __init__(
        self,
        get_telemetry: Callable[[], dict[str, Any]],
        on_chat: Callable[[str], None],
        on_approval: Callable[[bool], None],
        on_action: Callable[[str], dict[str, Any]] | None = None,
        host: str = "127.0.0.1",
        port: int = 8443,
        use_tls: bool = True,
        allow_http_local: bool = False,
        storage_dir: Path | None = None,
    ) -> None:
        try:
            bind_ip = ipaddress.ip_address(host)
        except ValueError as exc:
            raise ValueError(f"RemotePWAServer host must be a valid IP address, got {host!r}.") from exc

        if not use_tls and not (allow_http_local and bind_ip.is_loopback):
            raise ValueError(
                "TLS is required for RemotePWAServer unless allow_http_local=True on a loopback address."
            )

        self.get_telemetry = get_telemetry
        self.on_chat = on_chat
        self.on_approval = on_approval
        self.on_action = on_action
        self.host = host
        self.port = port
        self.use_tls = use_tls
        self.allow_http_local = allow_http_local
        self.storage_dir = storage_dir or data_dir()

        self.devices = RemoteDeviceStore(self.storage_dir / "remote_devices.json")
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._messages: deque[dict[str, str]] = deque(maxlen=_MAX_MESSAGES)
        self._pending_approval: str | None = None
        self._pair_code_hash: str | None = None
        self._pair_expires: float = 0.0
        self._pair_attempts: int = 0
        self._icon_192 = _render_icon_png(192)
        self._icon_512 = _render_icon_png(512)

    # ------------------------------------------------------------ state push --
    def add_message(self, role: str, text: str) -> None:
        clean_role = role if role in ("user", "ultron", "system", "alert") else "system"
        clean_text = (text or "").strip()
        if not clean_text:
            return
        with self._lock:
            self._messages.append({"role": clean_role, "text": clean_text[:_MAX_CHAT_CHARS]})

    def set_pending_approval(self, action: str | None) -> None:
        with self._lock:
            self._pending_approval = (action or "").strip() or None

    # --------------------------------------------------------------- pairing --
    def create_pairing_code(self, ttl_sec: int = 180) -> dict[str, Any]:
        raw = "".join(secrets.choice(_PAIR_ALPHABET) for _ in range(8))
        formatted = f"{raw[:4]}-{raw[4:]}"
        with self._lock:
            self._pair_code_hash = _hash_token(raw)
            self._pair_expires = time.monotonic() + max(30, ttl_sec)
            self._pair_attempts = 0
        urls = self.access_urls()
        primary = urls[0] if urls else f"{'https' if self.use_tls else 'http'}://{self.host}:{self.port}/"
        return {
            "code": formatted,
            "expires_in_sec": max(30, ttl_sec),
            "urls": urls,
            "pair_link": f"{primary}#pair={formatted}",
        }

    def access_urls(self) -> list[str]:
        scheme = "https" if self.use_tls else "http"
        if self.host == "0.0.0.0":
            ips = _detect_local_ips() or ["127.0.0.1"]
            return [f"{scheme}://{ip}:{self.port}/" for ip in ips]
        host_fmt = f"[{self.host}]" if ":" in self.host else self.host
        return [f"{scheme}://{host_fmt}:{self.port}/"]

    def _claim_pairing_code(self, code: str, device_name: str) -> tuple[dict[str, Any] | None, str]:
        normalized = "".join(ch for ch in (code or "").upper() if ch.isalnum())
        with self._lock:
            if not self._pair_code_hash or time.monotonic() > self._pair_expires:
                self._pair_code_hash = None
                return None, "No active pairing code (or code expired). Generate a new one on your PC."
            if self._pair_attempts >= _MAX_PAIR_ATTEMPTS:
                self._pair_code_hash = None
                return None, "Too many failed pairing attempts. Generate a new code on your PC."
            if not normalized or not hmac.compare_digest(_hash_token(normalized), self._pair_code_hash):
                self._pair_attempts += 1
                if self._pair_attempts >= _MAX_PAIR_ATTEMPTS:
                    self._pair_code_hash = None
                return None, "Invalid pairing code."
            self._pair_code_hash = None
            self._pair_expires = 0.0
            self._pair_attempts = 0

        device_id, token = self.devices.add_device(device_name)
        return {"device_id": device_id, "token": token, "device_name": device_name or "Phone PWA"}, ""

    # -------------------------------------------------------------- lifecycle --
    def start(self) -> int:
        if self._server is not None:
            return self.port
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def setup(self) -> None:
                super().setup()
                self.connection.settimeout(8)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send(self, status: int, content_type: str, body: bytes, cache: str = "no-store") -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", cache)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header(
                    "Permissions-Policy",
                    "microphone=(), camera=(), display-capture=(), geolocation=()",
                )
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                    "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                )
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, status: int, data: dict[str, Any]) -> None:
                self._send(status, "application/json; charset=utf-8", json.dumps(data).encode("utf-8"))

            def _read_json(self, max_bytes: int = 8192) -> dict[str, Any] | None:
                if self.headers.get_content_type() != "application/json":
                    self._send_json(415, {"error": "Expected application/json."})
                    return None
                try:
                    length = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    length = -1
                if length < 0 or length > max_bytes:
                    self._send_json(413, {"error": "Invalid request size."})
                    return None
                try:
                    data = json.loads(self.rfile.read(length).decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json(400, {"error": "Invalid JSON."})
                    return None
                if not isinstance(data, dict):
                    self._send_json(400, {"error": "JSON object expected."})
                    return None
                return data

            def _same_origin_if_present(self) -> bool:
                origin = self.headers.get("Origin", "")
                host = self.headers.get("Host", "")
                if not origin:
                    return True
                expected_scheme = "https" if parent.use_tls else "http"
                return bool(host) and origin.lower() == f"{expected_scheme}://{host}".lower()

            def _auth_device(self) -> dict[str, Any] | None:
                if not self._same_origin_if_present():
                    self._send_json(421, {"error": "Origin mismatch."})
                    return None
                auth = self.headers.get("Authorization", "")
                token = auth[7:].strip() if auth.startswith("Bearer ") else self.headers.get("X-Ultron-Token", "").strip()
                dev = parent.devices.verify(token)
                if dev is None:
                    self._send_json(401, {"error": "Authentication required."})
                    return None
                return dev

            def do_GET(self) -> None:  # noqa: N802
                path = self.path.split("?", 1)[0]
                if path == "/":
                    self._send(200, "text/html; charset=utf-8", _PWA_HTML.encode("utf-8"))
                    return
                if path == "/manifest.webmanifest":
                    self._send(200, "application/manifest+json; charset=utf-8", _MANIFEST_JSON.encode("utf-8"), cache="public, max-age=3600")
                    return
                if path == "/sw.js":
                    self._send(200, "application/javascript; charset=utf-8", _SW_JS.encode("utf-8"))
                    return
                if path == "/icon.svg":
                    self._send(200, "image/svg+xml; charset=utf-8", _ICON_SVG.encode("utf-8"), cache="public, max-age=86400")
                    return
                if path == "/icon-192.png" and parent._icon_192 is not None:
                    self._send(200, "image/png", parent._icon_192, cache="public, max-age=86400")
                    return
                if path == "/icon-512.png" and parent._icon_512 is not None:
                    self._send(200, "image/png", parent._icon_512, cache="public, max-age=86400")
                    return
                if path == "/api/status":
                    dev = self._auth_device()
                    if dev is None:
                        return
                    with parent._lock:
                        msgs = list(parent._messages)
                        pending = parent._pending_approval
                    self._send_json(
                        200,
                        {
                            "device_name": dev["device_name"],
                            "paired_devices": parent.devices.count(),
                            "telemetry": _public_telemetry(parent.get_telemetry()),
                            "pending_approval": pending,
                            "messages": msgs,
                        },
                    )
                    return
                self._send_json(404, {"error": "Not found."})

            def do_POST(self) -> None:  # noqa: N802
                path = self.path.split("?", 1)[0]
                if path == "/api/pair/claim":
                    if not self._same_origin_if_present():
                        self._send_json(421, {"error": "Origin mismatch."})
                        return
                    data = self._read_json()
                    if data is None:
                        return
                    claimed, err = parent._claim_pairing_code(
                        str(data.get("code", "")),
                        str(data.get("device_name", "")),
                    )
                    if claimed is None:
                        self._send_json(403, {"error": err})
                        return
                    self._send_json(200, claimed)
                    return

                dev = self._auth_device()
                if dev is None:
                    return

                if path == "/api/disconnect":
                    parent.devices.revoke(dev["device_id"])
                    self._send_json(200, {"ok": True, "disconnected": True})
                    return

                data = self._read_json()
                if data is None:
                    return

                if path == "/api/chat":
                    text = str(data.get("text", "")).strip()
                    if not text or len(text) > _MAX_CHAT_CHARS:
                        self._send_json(400, {"error": "Message text must be 1 to 2000 characters."})
                        return
                    parent.add_message("user", text)
                    parent.on_chat(text)
                    self._send_json(200, {"ok": True, "queued": True})
                    return

                if path == "/api/approve":
                    decision = str(data.get("decision", "")).strip().lower()
                    if decision not in ("approve", "deny"):
                        self._send_json(400, {"error": "Decision must be 'approve' or 'deny'."})
                        return
                    with parent._lock:
                        has_pending = parent._pending_approval is not None
                    if not has_pending:
                        self._send_json(409, {"error": "No pending approval."})
                        return
                    parent.on_approval(decision == "approve")
                    self._send_json(200, {"ok": True, "approved": decision == "approve"})
                    return

                if path == "/api/action":
                    action = str(data.get("action", "")).strip()
                    if action not in {"privacy", "emergency_stop"}:
                        self._send_json(400, {"error": "Unsupported action."})
                        return
                    res = parent.on_action(action) if parent.on_action else {"ok": False}
                    self._send_json(200, res)
                    return

                self._send_json(404, {"error": "Not found."})

        server = ThreadingHTTPServer((self.host, self.port), Handler)
        if self.use_tls:
            cert_path, key_path = ensure_tls_certificate(self.storage_dir / "remote_tls")
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
            server.socket = ctx.wrap_socket(server.socket, server_side=True)

        self._server = server
        self.port = int(server.server_address[1])
        self._thread = threading.Thread(target=server.serve_forever, name="ultron-remote-pwa", daemon=True)
        self._thread.start()
        log.info("ULTRON Remote PWA listening on %s", ", ".join(self.access_urls()))
        return self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
