"""Runs the real main() with stubs for modules that were not part of the bundle (router/orchestrator/skills/
writer) and a fake UI, then drives the callbacks the way the voice loop / HUD would."""
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import conftest_stubs; conftest_stubs.install()

TMP = tempfile.mkdtemp()
os.environ.update(ULTRON_MEMORY_DB=os.path.join(TMP, "m.sqlite3"), ULTRON_ASSISTANT_DB=os.path.join(TMP, "a.sqlite3"),
                  ASSISTANT_PROVIDER="ollama", TTS_PROVIDER="local")


def stub(name, **attrs):
    m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m; return m

class ModelRouter: ...
class WorkspaceWriter:
    base_path = Path(TMP) / "workspaces"
class SkillsManager:
    def __init__(self, *_): ...
    def sync_skills(self): return {"git_sync": "n/a", "skills_count": 0, "updated_at": ""}
    def load_skills_context(self): return ""
GRAPH_STATES = []
class _Graph:
    def invoke(self, st):
        GRAPH_STATES.append(st)
        return {"project_dir": str(Path(TMP) / "workspaces" / "p1"), "written_files": ["a.py", "b.py"], "security_loop_count": 2,
                "client_package": "pkg", "has_blocking_security": False}
stub("core.model_router", ModelRouter=ModelRouter)
stub("core.orchestrator", build_ultron_graph=lambda *a, **k: _Graph())
stub("tools.skills_manager", SkillsManager=SkillsManager)
stub("tools.workspace_writer", WorkspaceWriter=WorkspaceWriter)
(Path(TMP) / "workspaces" / "p1").mkdir(parents=True)

# tray_ui imports tkinter/pystray; main imports tray_ui -> provide fakes before importing main
import threading
STOP = threading.Event()

class FakeUI:
    instances = []
    def __init__(self, **kw):
        self.kw = kw; self.calls = []; self.auto = False; self.result = None; FakeUI.instances.append(self)
    def set_status(self, s): self.calls.append(("status", s))
    def hud_message(self, r, t): self.calls.append(("msg", r, t))
    def hud_state(self, s): self.calls.append(("state", s))
    def show_hud(self): self.calls.append(("show",))
    def wake(self): self.calls.append(("wake",))
    def set_request_text(self, t): self.calls.append(("request", t))
    def auto_run_enabled(self): return self.auto
    def start_mission(self, r, u=""):
        self.calls.append(("mission", r, u)); self.result = self.kw["on_submit_mission"](r, u)
    def start(self, on_exit):
        self.calls.append(("started",)); STOP.wait(30)   # the real UI blocks here until Exit

class FakeListener:
    instances = []
    def __init__(self, **kw): self.kw = kw; self.follow_ups = 0; self.paused = None; FakeListener.instances.append(self)
    def start(self): pass
    def stop(self): pass
    def listen_once(self, *a, **k): return True
    def open_follow_up_window(self): self.follow_ups += 1; return True
    def set_paused(self, p): self.paused = p

stub("triggers.tray_ui", UltronDesktopUI=FakeUI, MemoryFilterKind=str)
import main as main_mod
main_mod.DoubleClapListener = FakeListener


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond(): return True
        time.sleep(0.02)
    return False


class MainWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.thread = threading.Thread(target=main_mod.main, args=(["--no-greeting", "--no-sentinel"],), daemon=True)
        cls.thread.start()
        assert wait_for(lambda: FakeUI.instances and ("started",) in FakeUI.instances[-1].calls)
        cls.ui = FakeUI.instances[-1]; cls.listener = FakeListener.instances[-1]

    @classmethod
    def tearDownClass(cls):
        STOP.set(); cls.thread.join(5)

    def msgs(self): return [c for c in self.ui.calls if c[0] == "msg"]

    def test_hud_text_goes_through_assistant_and_orb_states(self):
        self.ui.kw["on_hud_message"]("what time is it")
        self.assertTrue(wait_for(lambda: any(m[1] == "ultron" and m[2].startswith("It is") for m in self.msgs())))
        self.assertTrue(wait_for(lambda: self.ui.calls.count(("state", "idle")) >= 1))
        self.assertIn(("state", "thinking"), self.ui.calls)

    def test_voice_mission_needs_confirmation_then_runs_and_announces(self):
        self.ui.auto = False
        n_missions = sum(1 for c in self.ui.calls if c[0] == "mission")
        self.listener.kw["on_transcript"]("build me a booking app with login")
        self.assertTrue(wait_for(lambda: any("Shall I proceed" in m[2] for m in self.msgs())))
        self.assertEqual(sum(1 for c in self.ui.calls if c[0] == "mission"), n_missions)  # nothing started yet
        self.assertTrue(wait_for(lambda: self.listener.follow_ups >= 1))                  # asked a question -> listens again
        self.listener.kw["on_transcript"]("yes go ahead")
        self.assertTrue(wait_for(lambda: sum(1 for c in self.ui.calls if c[0] == "mission") == n_missions + 1))
        self.assertTrue(wait_for(lambda: any(s["request"] == "build me a booking app with login" for s in GRAPH_STATES)))
        self.assertIn("Security Audit Cycles: 2", self.ui.result["client_package"])
        self.assertTrue(wait_for(lambda: any("Mission complete" in m[2] for m in self.msgs())))

    def test_autorun_skips_voice_confirmation(self):
        self.ui.auto = True
        n = sum(1 for c in self.ui.calls if c[0] == "mission")
        self.listener.kw["on_transcript"]("create a REST api for invoices")
        self.assertTrue(wait_for(lambda: sum(1 for c in self.ui.calls if c[0] == "mission") == n + 1))
        self.assertTrue(wait_for(lambda: any(s["request"] == "create a REST api for invoices" for s in GRAPH_STATES)))
        self.assertTrue(wait_for(lambda: any("Mission complete" in m[2] for m in self.msgs())))
        self.ui.auto = False

    def test_clap_wakes_ui_and_pause_toggle(self):
        self.listener.kw["on_double_clap"](); self.assertIn(("wake",), self.ui.calls)
        self.ui.kw["on_toggle_mute_mic"](True); self.assertTrue(self.listener.paused)

    def test_timer_then_silence_is_quiet(self):
        self.ui.kw["on_hud_message"]("set a timer for 5 minutes")
        self.assertTrue(wait_for(lambda: any("Timer set for 5 minutes" in m[2] for m in self.msgs())))
        self.ui.kw["on_hud_message"]("stop")
        n = len(self.msgs()); time.sleep(0.3); self.assertEqual(len(self.msgs()), n)

    def test_memory_callbacks_roundtrip(self):
        mid = self.ui.kw["on_save_preference"]("tech_stack", "FastAPI", "Use FastAPI", ["api"])
        self.assertTrue(any(r["id"] == mid for r in self.ui.kw["on_list_memories"]("tech_stack")))
        self.assertEqual(self.ui.kw["on_import_memories"](self.ui.kw["on_export_memories"]("all"))["imported"], 0)
        self.assertTrue(self.ui.kw["on_delete_memory"](mid))


if __name__ == "__main__":
    unittest.main(verbosity=2)
