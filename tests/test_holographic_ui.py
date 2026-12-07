"""Tests for ULTRON's Holographic HUD and HolographicWebServer."""

from __future__ import annotations

import json
import sys
import urllib.error
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from triggers.holo_web import HolographicWebServer


class HoloWebTests(unittest.TestCase):
    def test_serves_hologram_html_and_live_telemetry(self) -> None:
        actions: list[str] = []
        srv = HolographicWebServer(
            get_telemetry=lambda: {"state": "thinking", "cpu_percent": 22.5, "ram_percent": 41.0},
            on_action=lambda a: actions.append(a) or {"ok": True, "action": a},
            port=0,
        )
        port = srv.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                html = resp.read().decode("utf-8")
            self.assertIn("U L T R O N // GUARDIAN HOLOGRAM", html)
            self.assertIn("prefers-reduced-motion", html)
            self.assertIn("X-ULTRON-Token", html)
            token = srv.pairing_info()["token"]

            with self.assertRaises(urllib.error.HTTPError) as denied:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/telemetry", timeout=5)
            self.assertEqual(denied.exception.code, 401)

            telemetry_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/telemetry",
                headers={"X-ULTRON-Token": token},
            )
            with urllib.request.urlopen(telemetry_req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["state"], "thinking")
            self.assertEqual(data["cpu_percent"], 22.5)

            denied_action = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/action",
                data=json.dumps({"action": "emergency_stop"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as denied_post:
                urllib.request.urlopen(denied_action, timeout=5)
            self.assertEqual(denied_post.exception.code, 401)

            unknown_action = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/action",
                data=json.dumps({"action": "run_command"}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-ULTRON-Token": token},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as denied_unknown:
                urllib.request.urlopen(unknown_action, timeout=5)
            self.assertEqual(denied_unknown.exception.code, 400)

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/action",
                data=json.dumps({"action": "emergency_stop"}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-ULTRON-Token": token},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(res["ok"])
            self.assertEqual(actions, ["emergency_stop"])
        finally:
            srv.stop()


class HoloHUDTests(unittest.TestCase):
    def test_hud_states_mute_guard_and_guardian_controls(self) -> None:
        tk = MagicMock(name="tkinter")
        tk.END = "end"
        sys.modules["tkinter"] = tk
        sys.modules.pop("triggers.hud", None)
        import triggers.hud as hud_mod

        # Make BooleanVar track actual values
        class FakeVar:
            def __init__(self, _master=None, value=False):
                self._v = value
            def get(self):
                return self._v
            def set(self, v):
                self._v = v

        tk.BooleanVar.side_effect = FakeVar
        tk.StringVar.side_effect = FakeVar

        silenced: list[str] = []
        stopped: list[str] = []
        muted_calls: list[bool] = []
        sentinel_calls: list[bool] = []

        hud = hud_mod.AssistantHUD(
            tk.Tk(),
            on_send=lambda _t: None,
            on_silence=lambda: silenced.append("silence"),
            on_emergency_stop=lambda: stopped.append("stop"),
            on_toggle_mute_mic=muted_calls.append,
            on_toggle_sentinel=sentinel_calls.append,
            get_telemetry=lambda: {"cpu_percent": 15.0, "ram_percent": 30.0, "disk_free_gb": 100.0, "active_tasks": 1, "loaded_models": 1},
        )
        hud.set_state("planning")
        self.assertEqual(hud._state, "planning")
        hud.select_view("guardian")
        self.assertEqual(hud._active_view, "guardian")

        # Privacy shutdown mutes mic and disables sentinel; listening must be blocked while muted
        hud._privacy_shutdown()
        self.assertEqual(muted_calls[-1], True)
        self.assertEqual(sentinel_calls[-1], False)
        hud.set_state("listening")
        self.assertEqual(hud._state, "idle")

        # Emergency stop triggers silence + emergency stop + critical state
        hud._emergency_stop()
        self.assertEqual(silenced, ["silence"])
        self.assertEqual(stopped, ["stop"])
        self.assertEqual(hud._state, "critical")


if __name__ == "__main__":
    unittest.main(verbosity=2)
