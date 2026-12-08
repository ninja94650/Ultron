"""Tests for video-inspired features: natural-language file management, interruptible live session, and device pairing."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.live_session import LiveVoiceSession
from tools.file_manager import find_files, organize_folder, rename_file
from triggers.holo_web import HolographicWebServer


class FileManagerTests(unittest.TestCase):
    def test_find_rename_and_organize_folder(self) -> None:
        # Use a temp folder inside PROJECT_ROOT/.ai-studio so it passes _resolve_safe_base
        tmp_root = ROOT / ".ai-studio" / "tmp_test_fm"
        tmp_root.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=str(tmp_root)) as tmp:
                p = Path(tmp)
                (p / "notes.txt").write_text("hi", encoding="utf-8")
                (p / "photo.png").write_bytes(b"PNG")
                (p / "script.py").write_text("print(1)", encoding="utf-8")

                found = find_files("notes", root_dir=tmp)
                self.assertIn("notes.txt", found)

                res = rename_file(str(p / "notes.txt"), "todo.txt")
                self.assertIn("Renamed", res)
                self.assertTrue((p / "todo.txt").is_file())

                with self.assertRaises(ValueError):
                    rename_file(str(p / "todo.txt"), "../escape.txt")

                dry = organize_folder(tmp, dry_run=True)
                self.assertIn("Dry-run", dry)
                self.assertTrue((p / "todo.txt").is_file())

                done = organize_folder(tmp, dry_run=False)
                self.assertIn("Organized files", done)
                self.assertTrue((p / "Documents" / "todo.txt").is_file())
                self.assertTrue((p / "Images" / "photo.png").is_file())
                self.assertTrue((p / "Code" / "script.py").is_file())
        finally:
            try:
                tmp_root.rmdir()
            except OSError:
                pass


class LiveSessionTests(unittest.TestCase):
    def test_interrupt_cancels_active_turn_and_stops_voice(self) -> None:
        stopped: list[str] = []

        def responder(prompt: str, cancelled) -> str:
            if "interrupt_me" in prompt:
                cancelled.set()
                return "partial"
            return f"echo: {prompt}"

        session = LiveVoiceSession(responder=responder, on_interrupt=lambda: stopped.append("stop"))
        t1 = session.send_turn("hello")
        self.assertEqual(t1.response_text, "echo: hello")

        t2 = session.send_turn("interrupt_me")
        self.assertTrue(t2.cancelled.is_set())
        self.assertEqual(t2.response_text, "")
        self.assertGreaterEqual(len(stopped), 1)


class DevicePairingTests(unittest.TestCase):
    def test_pairing_endpoint_returns_token_and_url(self) -> None:
        srv = HolographicWebServer(get_telemetry=lambda: {"state": "idle"}, port=0)
        port = srv.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/pair", timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self.assertIn("token", data)
            self.assertIn(f"127.0.0.1:{port}", data["url"])
            self.assertNotIn(data["token"], data["url"])
            self.assertNotIn("lan_hint", data)
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
