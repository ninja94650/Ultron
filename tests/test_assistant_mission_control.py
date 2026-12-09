import os
import tempfile
import unittest

from core.assistant import UltronAssistant
from core.mission_control import PermissionMode


class FakeTool:
    def __init__(self, name):
        self.name = name
        self.description = "test tool"
        self.risky = name == "open_app"
        self.untrusted = name in {"inspect_screen", "read_clipboard"}
        self.params = {}

class FakeTools:
    def __init__(self):
        self.items = {name: FakeTool(name) for name in ("open_app", "inspect_screen", "read_clipboard", "start_mission")}
        self.calls = []
    def names(self):
        return list(self.items)
    def get(self, name):
        return self.items.get(name)
    def call(self, name, args=None):
        self.calls.append((name, args or {}))
        return "executed"

class FakeMemory:
    pass

class MissionControlAssistantTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["ULTRON_DATA_DIR"] = self.tmp.name
        self.tools = FakeTools()
        self.assistant = UltronAssistant(
            memory=FakeMemory(), tools=self.tools,
            permission_mode=lambda: PermissionMode.SAFE,
            external_data_consent=lambda _tool: False,
        )

    def tearDown(self):
        self.assistant.shutdown()
        os.environ.pop("ULTRON_DATA_DIR", None)
        self.tmp.cleanup()

    def test_sensitive_action_requires_one_shot_approval(self):
        reply = self.assistant._call_tool_gated("open_app", {"name": "notepad"}, "text", False)
        self.assertTrue(reply.expects_reply)
        self.assertEqual(self.tools.calls, [])
        pending = self.assistant._take_pending()
        result = self.assistant._resolve_pending(pending, "yes go ahead", "text")
        self.assertEqual(result.text, "executed")
        self.assertEqual(len(self.tools.calls), 1)
        events = [item["event"] for item in self.assistant.mission_audit.recent()]
        self.assertIn("approval_requested", events)
        self.assertIn("approval_granted", events)
        self.assertIn("approval_consumed", events)

    def test_legacy_auto_confirm_cannot_bypass_mission_control(self):
        self.assistant.auto_confirm = lambda: True
        reply = self.assistant._call_tool_gated("open_app", {"name": "notepad"}, "text", False)
        self.assertTrue(reply.expects_reply)
        self.assertEqual(self.tools.calls, [])

    def test_external_data_is_blocked_without_consent(self):
        reply = self.assistant._call_tool_gated("inspect_screen", {"question": "read error"}, "text", False)
        self.assertEqual(reply.handled_by, "security")
        self.assertEqual(self.tools.calls, [])
        events = [item["event"] for item in self.assistant.mission_audit.recent()]
        self.assertIn("external_transmission_blocked", events)

    def test_approval_does_not_survive_argument_tampering(self):
        reply = self.assistant._call_tool_gated("open_app", {"name": "notepad"}, "text", False)
        self.assertTrue(reply.expects_reply)
        pending = self.assistant._take_pending()
        pending["args"] = {"name": "powershell"}
        result = self.assistant._resolve_pending(pending, "yes", "text")
        self.assertIn("Approval expired or did not match", result.text)
        self.assertEqual(self.tools.calls, [])

if __name__ == "__main__":
    unittest.main()
