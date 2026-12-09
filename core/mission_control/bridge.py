"""Authenticated loopback bridge between Electron main and the ULTRON engine.

The bearer secret is supplied only to the Python child process and Electron main.
The renderer never receives it. This server deliberately exposes a tiny allowlist.
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import urlsplit

log = logging.getLogger(__name__)
_MAX_BODY = 64 * 1024


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


class LoopbackBridge:
    def __init__(
        self,
        token: str,
        port: int,
        status_provider: Callable[[], dict[str, Any]],
        stop_callback: Callable[[], dict[str, Any]],
    ) -> None:
        if len(token) < 32:
            raise ValueError("Bridge token must contain at least 256 bits")
        if not 0 <= int(port) <= 65535:
            raise ValueError("Bridge port is invalid")
        self._token = token.encode("utf-8")
        self._status_provider = status_provider
        self._stop_callback = stop_callback
        self._httpd: _Server | None = None
        self._thread: threading.Thread | None = None

        owner = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "ULTRON-Bridge"
            sys_version = ""

            def log_message(self, fmt: str, *args: Any) -> None:
                log.info("bridge %s - %s", self.client_address[0], fmt % args)

            def _json(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(raw)

            def _authorized(self) -> bool:
                if self.client_address[0] not in ("127.0.0.1", "::1"):
                    return False
                auth = self.headers.get("Authorization", "")
                scheme, _, supplied = auth.partition(" ")
                return scheme.lower() == "bearer" and bool(supplied) and hmac.compare_digest(
                    supplied.encode("utf-8"), owner._token
                )

            def _dispatch(self) -> None:
                parsed = urlsplit(self.path)
                if parsed.query or parsed.fragment or parsed.path not in {
                    "/v1/health", "/v1/status", "/v1/stop"
                }:
                    self._json(404, {"error": "not_found"})
                    return
                if not self._authorized():
                    self._json(401, {"error": "unauthorized"})
                    return
                if self.command == "GET" and parsed.path == "/v1/health":
                    self._json(200, {"ok": True, "service": "ultron-bridge", "version": 1})
                    return
                if self.command == "GET" and parsed.path == "/v1/status":
                    try:
                        status = owner._status_provider()
                        self._json(200, {"ok": True, "status": status})
                    except Exception:
                        log.exception("Bridge status provider failed")
                        self._json(503, {"error": "status_unavailable"})
                    return
                if self.command == "POST" and parsed.path == "/v1/stop":
                    if self.headers.get("Content-Length", "0") != "0":
                        self._json(400, {"error": "body_not_allowed"})
                        return
                    try:
                        result = owner._stop_callback()
                        self._json(200, {"ok": True, "result": result})
                    except Exception:
                        log.exception("Bridge STOP callback failed")
                        self._json(503, {"error": "stop_unavailable"})
                    return
                self._json(405, {"error": "method_not_allowed"})

            do_GET = _dispatch
            do_POST = _dispatch
            do_PUT = _dispatch
            do_PATCH = _dispatch
            do_DELETE = _dispatch

        self._handler = Handler
        self._port = int(port)

    @property
    def address(self) -> tuple[str, int]:
        return ("127.0.0.1", self._port)

    def start(self) -> None:
        if self._httpd is not None:
            return
        self._httpd = _Server(self.address, self._handler)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="ultron-loopback-bridge", daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        server, self._httpd = self._httpd, None
        if server is not None:
            server.shutdown()
            server.server_close()
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)


def bridge_from_environment(
    status_provider: Callable[[], dict[str, Any]],
    stop_callback: Callable[[], dict[str, Any]],
) -> LoopbackBridge | None:
    raw_port = os.getenv("ULTRON_BRIDGE_PORT", "").strip()
    token = os.getenv("ULTRON_BRIDGE_TOKEN", "").strip()
    if not raw_port and not token:
        return None
    if not raw_port or not token:
        raise RuntimeError("Incomplete bridge configuration; refusing to start")
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise RuntimeError("Invalid bridge port") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("Bridge port is invalid")
    bridge = LoopbackBridge(token, port, status_provider, stop_callback)
    bridge.start()
    return bridge
