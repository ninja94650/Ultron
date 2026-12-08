"""Tests for ULTRON's encrypted Private Remote PWA server."""

from __future__ import annotations

import json
import ssl
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from triggers.remote_pwa import RemotePWAServer, _find_openssl


class RemotePWAServerTests(unittest.TestCase):
    def test_refuses_unencrypted_non_loopback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                RemotePWAServer(
                    get_telemetry=lambda: {},
                    on_chat=lambda _: None,
                    on_approval=lambda _: None,
                    host="0.0.0.0",
                    use_tls=False,
                    allow_http_local=True,
                    storage_dir=Path(tmp),
                )

    def test_pwa_pairing_chat_approval_and_disconnect_over_http_local(self) -> None:
        chats: list[str] = []
        approvals: list[bool] = []
        actions: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            srv = RemotePWAServer(
                get_telemetry=lambda: {
                    "state": "thinking",
                    "cpu_percent": 31.4,
                    "ram_percent": 55.2,
                    "disk_free_gb": 120.5,
                    "active_tasks": 1,
                    "mic_muted": True,
                    "sentinel": True,
                    "secret_key": "must-not-leak",
                },
                on_chat=lambda text: chats.append(text),
                on_approval=lambda ok: approvals.append(ok),
                on_action=lambda act: actions.append(act) or {"ok": True, "action": act},
                host="127.0.0.1",
                port=0,
                use_tls=False,
                allow_http_local=True,
                storage_dir=Path(tmp),
            )
            port = srv.start()
            base = f"http://127.0.0.1:{port}"
            try:
                # 1. PWA assets & strict Permissions-Policy
                with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
                    html = resp.read().decode("utf-8")
                    perm_policy = resp.headers.get("Permissions-Policy", "")
                self.assertIn("ULTRON REMOTE", html)
                self.assertIn("manifest.webmanifest", html)
                self.assertIn("microphone=()", perm_policy)
                self.assertIn("display-capture=()", perm_policy)

                with urllib.request.urlopen(f"{base}/manifest.webmanifest", timeout=5) as resp:
                    manifest = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(manifest["display"], "standalone")

                with urllib.request.urlopen(f"{base}/sw.js", timeout=5) as resp:
                    sw = resp.read().decode("utf-8")
                self.assertIn("fetch", sw)

                # 2. Unauthenticated status is rejected
                with self.assertRaises(urllib.error.HTTPError) as unauth:
                    urllib.request.urlopen(f"{base}/api/status", timeout=5)
                self.assertEqual(unauth.exception.code, 401)
                unauth.exception.close()

                # 3. Pairing rate limit & one-time code claim
                pair_info = srv.create_pairing_code()
                bad_req = urllib.request.Request(
                    f"{base}/api/pair/claim",
                    data=json.dumps({"code": "WRONG123", "device_name": "Attacker"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as denied:
                    urllib.request.urlopen(bad_req, timeout=5)
                self.assertEqual(denied.exception.code, 403)
                denied.exception.close()

                claim_req = urllib.request.Request(
                    f"{base}/api/pair/claim",
                    data=json.dumps({"code": pair_info["code"], "device_name": "Pixel 9"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(claim_req, timeout=5) as resp:
                    claimed = json.loads(resp.read().decode("utf-8"))
                token = claimed["token"]
                self.assertEqual(claimed["device_name"], "Pixel 9")

                # Reusing the same pairing code must fail
                with self.assertRaises(urllib.error.HTTPError) as reuse:
                    urllib.request.urlopen(claim_req, timeout=5)
                self.assertEqual(reuse.exception.code, 403)
                reuse.exception.close()

                # Token must be hashed on disk, not stored in plaintext
                stored_raw = (Path(tmp) / "remote_devices.json").read_text(encoding="utf-8")
                self.assertNotIn(token, stored_raw)

                # 4. Authenticated status, chat, approval, and privacy action
                auth_headers = {"Authorization": f"Bearer {token}"}
                srv.set_pending_approval("start_mission('deploy')")
                status_req = urllib.request.Request(f"{base}/api/status", headers=auth_headers)
                with urllib.request.urlopen(status_req, timeout=5) as resp:
                    status = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(status["device_name"], "Pixel 9")
                self.assertEqual(status["telemetry"]["cpu_percent"], 31.4)
                self.assertNotIn("secret_key", status["telemetry"])
                self.assertEqual(status["pending_approval"], "start_mission('deploy')")

                chat_req = urllib.request.Request(
                    f"{base}/api/chat",
                    data=json.dumps({"text": "status report"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", **auth_headers},
                    method="POST",
                )
                with urllib.request.urlopen(chat_req, timeout=5) as resp:
                    self.assertTrue(json.loads(resp.read().decode("utf-8"))["ok"])
                self.assertEqual(chats, ["status report"])

                app_req = urllib.request.Request(
                    f"{base}/api/approve",
                    data=json.dumps({"decision": "approve"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", **auth_headers},
                    method="POST",
                )
                with urllib.request.urlopen(app_req, timeout=5) as resp:
                    self.assertTrue(json.loads(resp.read().decode("utf-8"))["approved"])
                self.assertEqual(approvals, [True])

                act_req = urllib.request.Request(
                    f"{base}/api/action",
                    data=json.dumps({"action": "privacy"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", **auth_headers},
                    method="POST",
                )
                with urllib.request.urlopen(act_req, timeout=5) as resp:
                    self.assertTrue(json.loads(resp.read().decode("utf-8"))["ok"])
                self.assertEqual(actions, ["privacy"])

                # 5. Disconnect revokes the token immediately
                disc_req = urllib.request.Request(
                    f"{base}/api/disconnect",
                    headers=auth_headers,
                    method="POST",
                )
                with urllib.request.urlopen(disc_req, timeout=5) as resp:
                    self.assertTrue(json.loads(resp.read().decode("utf-8"))["disconnected"])

                with self.assertRaises(urllib.error.HTTPError) as revoked:
                    urllib.request.urlopen(status_req, timeout=5)
                self.assertEqual(revoked.exception.code, 401)
                revoked.exception.close()
            finally:
                srv.stop()

    @unittest.skipUnless(_find_openssl() is not None, "OpenSSL binary required for TLS cert generation test")
    def test_tls_https_server_serves_encrypted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = RemotePWAServer(
                get_telemetry=lambda: {"state": "idle"},
                on_chat=lambda _: None,
                on_approval=lambda _: None,
                host="127.0.0.1",
                port=0,
                use_tls=True,
                storage_dir=Path(tmp),
            )
            port = srv.start()
            try:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                with urllib.request.urlopen(f"https://127.0.0.1:{port}/manifest.webmanifest", context=ctx, timeout=5) as resp:
                    manifest = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(manifest["short_name"], "ULTRON")
            finally:
                srv.stop()


if __name__ == "__main__":
    unittest.main()
