"""Lightweight HTTP server for the ULTRON React/Vite Web GUI."""

from __future__ import annotations

import json
import logging
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("ultron.web_server")


def _make_handler(
    dist_dir: Path,
    on_command: Callable[[str], str],
) -> type[BaseHTTPRequestHandler]:
    class UltronWebHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            log.debug("web: " + format, *args)

        def _send_cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self._send_cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._send_cors()
            self.end_headers()

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/api/health":
                self._send_json(200, {"status": "ok"})
                return
            if path == "/api/system-update/version":
                self._send_json(200, {"version": "1.0.0", "backend": "ultron-python"})
                return

            if not dist_dir.exists():
                self._send_json(
                    503,
                    {"error": "GUI build not found. Run 'npm run build' in gui/."},
                )
                return

            rel = path.lstrip("/") or "index.html"
            target = (dist_dir / rel).resolve()
            if not str(target).startswith(str(dist_dir.resolve())) or not target.is_file():
                target = dist_dir / "index.html"

            if not target.is_file():
                self._send_json(404, {"error": "Not found"})
                return

            ctype, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(200)
            self._send_cors()
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                self._send_json(400, {"error": "Invalid JSON"})
                return

            if path in ("/api/ai/chat", "/api/ai/command"):
                prompt = str(
                    data.get("message")
                    or data.get("prompt")
                    or data.get("command")
                    or ""
                ).strip()
                if not prompt:
                    self._send_json(400, {"error": "Missing message/prompt/command"})
                    return
                try:
                    reply = on_command(prompt)
                    self._send_json(200, {"reply": reply, "text": reply, "status": "ok"})
                except Exception as exc:
                    log.exception("Web command failed")
                    self._send_json(500, {"error": str(exc)})
                return

            self._send_json(404, {"error": f"Unknown endpoint: {path}"})

    return UltronWebHandler


class WebGUIServer:
    """Background HTTP server serving the ULTRON Web GUI and API."""

    def __init__(
        self,
        dist_dir: Path,
        on_command: Callable[[str], str],
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        self.host = host
        self.port = port
        handler = _make_handler(dist_dir, on_command)
        self._server = ThreadingHTTPServer((host, port), handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="ultron-web-gui",
            daemon=True,
        )

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        self._thread.start()
        log.info("Web GUI server listening at %s", self.url)

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
