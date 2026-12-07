import os
import unittest
from unittest.mock import patch

from tools.system_tools import build_tools


class ToolSecurityRegistrationTests(unittest.TestCase):
    def test_mutating_desktop_and_plugin_tools_require_fresh_approval(self):
        registry = build_tools(memory=object(), scheduler=object(), sentinel=object())
        for name in ("desktop_click", "desktop_type", "desktop_hotkey", "desktop_scroll", "plugin_run"):
            with self.subTest(name=name):
                self.assertTrue(registry.get(name).approval_required)

    def test_desktop_control_is_disabled_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            registry = build_tools(memory=object(), scheduler=object(), sentinel=object())
            result = registry.call("desktop_observe", {})
        self.assertIn("ULTRON_DESKTOP_CONTROL_ENABLED=true", result)

    def test_desktop_observe_is_marked_untrusted(self):
        registry = build_tools(memory=object(), scheduler=object(), sentinel=object())
        self.assertTrue(registry.get("desktop_observe").untrusted)
        self.assertTrue(registry.get("desktop_recover").untrusted)
        self.assertTrue(registry.get("plugin_run").untrusted)
        self.assertTrue(registry.get("plugin_list").untrusted)


if __name__ == "__main__":
    unittest.main()
