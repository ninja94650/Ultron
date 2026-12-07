"""Headless smoke test for the Tk UI wiring using a mocked tkinter (verifies names, wiring and event routing,
not pixels). Run the real UI once on your machine to check the look and feel."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def install_mocks():
    tk = MagicMock(name="tkinter")
    tk.END = "end"; tk.WORD = "word"
    class TclError(Exception): ...
    tk.TclError = TclError
    for name in ("tkinter", "tkinter.filedialog", "tkinter.messagebox", "tkinter.scrolledtext"):
        sys.modules.pop(name, None)
    sys.modules["tkinter"] = tk
    sys.modules["tkinter.filedialog"] = tk.filedialog
    sys.modules["tkinter.messagebox"] = tk.messagebox
    sys.modules["tkinter.scrolledtext"] = tk.scrolledtext
    py = types.ModuleType("pystray"); py.Icon = MagicMock(); py.Menu = MagicMock(); py.MenuItem = MagicMock()
    py.Menu.SEPARATOR = object()
    sys.modules["pystray"] = py
    for m in ("triggers.tray_ui", "triggers.hud"):
        sys.modules.pop(m, None)
    return tk


class UISmoke(unittest.TestCase):
    def test_loop_builds_and_routes_events(self):
        tk = install_mocks()
        import triggers.tray_ui as ui_mod
        hud_calls = []
        sent = []
        ui = ui_mod.UltronDesktopUI(
            on_submit_mission=lambda r, u: {"scout_brief": "s", "client_package": "c"},
            on_hud_message=sent.append, on_listen_now=lambda: None, on_briefing=lambda: None,
            on_toggle_sentinel=lambda e: None, on_toggle_mute_mic=lambda e: None,
            on_silence_voice=lambda: None, on_inspect_screen=lambda q: "analysis",
            on_list_memories=lambda k: [], on_delete_memory=lambda i: True,
        )
        # Patch the HUD class used by the UI so we can observe routed events.
        class FakeHUD:
            def __init__(self, *a, **k): self.k = k
            def show(self): hud_calls.append("show")
            def add_message(self, r, t): hud_calls.append(("msg", r, t))
            def set_state(self, s): hud_calls.append(("state", s))
            def sync_sentinel(self, e): hud_calls.append(("sentinel", e))
        ui_mod.AssistantHUD = FakeHUD

        # capture after() callbacks, then queue events and run the poll loop once
        polls = []
        root = tk.Tk.return_value
        root.after.side_effect = lambda ms, fn=None, *a: polls.append(fn)
        executed = []
        ui.hud_message("ultron", "hello"); ui.hud_state("speaking"); ui.hud_sentinel(False); ui.show_hud()
        ui._ui_call(lambda: executed.append("ok")); ui._ui_call(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        ui.start_mission("build x", "https://e.com")
        ui.wake()
        ui._run_tk_loop()          # mainloop is a mock -> returns immediately
        self.assertTrue(polls, "poll loop was not scheduled")
        ui._req_entry = MagicMock()
        polls[0]()                  # run one poll iteration
        self.assertIn("show", hud_calls); self.assertIn(("msg", "ultron", "hello"), hud_calls)
        self.assertIn(("state", "speaking"), hud_calls); self.assertIn(("sentinel", False), hud_calls)
        self.assertEqual(executed, ["ok"])  # failing callback was contained
        self.assertFalse(ui.auto_run_enabled())

    def test_all_closures_free_of_dangling_exc(self):
        # Regression: lambdas/closures must not reference `exc` after its except block ends.
        src = (ROOT / "triggers" / "tray_ui.py").read_text()
        import re
        self.assertNotRegex(src, r"lambda[^\n]*str\(exc\)")
        self.assertEqual(len(re.findall(r"\.after\(\s*0", src)), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
