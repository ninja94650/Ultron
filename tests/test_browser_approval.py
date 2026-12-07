import unittest

from core.assistant import UltronAssistant
from tools.system_tools import Tool, ToolRegistry


class MemoryStub:
    def recent_turns(self, _limit):
        return []

    def log_turn(self, *_args):
        return None

    def format_context_for_prompt(self, *_args, **_kwargs):
        return ""


class ScriptedLLM:
    def __init__(self):
        self.outputs = [
            '{"tool":"browser_click","args":{"session_id":"session-1","target":"Continue"}}',
            '{"reply":"Action approved and completed."}',
        ]

    def available(self):
        return True

    def chat(self, *_args, **_kwargs):
        return self.outputs.pop(0)


class BrowserApprovalTests(unittest.TestCase):
    def test_browser_mutation_requires_approval_even_for_typed_autorun(self):
        calls = []
        registry = ToolRegistry()
        registry.register(Tool(
            name="browser_click",
            description="Click a browser control",
            params={"session_id": "session", "target": "label"},
            func=lambda **kwargs: calls.append(kwargs) or "clicked",
            risky=True,
            required=("session_id", "target"),
            approval_required=True,
        ))
        assistant = UltronAssistant(
            memory=MemoryStub(),
            tools=registry,
            llm=ScriptedLLM(),
            auto_confirm=lambda: True,
        )

        first = assistant.handle("click Continue", source="text")
        self.assertTrue(first.expects_reply)
        self.assertEqual(calls, [])

        second = assistant.handle("yes, proceed", source="text")
        self.assertEqual(calls, [{"session_id": "session-1", "target": "Continue"}])
        self.assertIn("clicked", second.text)


if __name__ == "__main__":
    unittest.main()
