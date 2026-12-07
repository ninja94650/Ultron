import json
import tempfile
import unittest
from pathlib import Path

from tools.plugin_runtime import PluginRuntime


class PluginRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.plugin_dir = self.root / "plugins"
        self.plugin_dir.mkdir()
        self.grants = self.root / "data" / "permissions.json"
        self.runtime = PluginRuntime(self.plugin_dir, self.grants)

    def tearDown(self):
        self.temp.cleanup()

    def write_manifest(self, plugin_id="demo-plugin", **overrides):
        folder = self.plugin_dir / plugin_id
        folder.mkdir(exist_ok=True)
        manifest = {
            "schema_version": 1,
            "plugin_id": plugin_id,
            "name": "Demo plugin",
            "version": "1.0.0",
            "description": "A declarative test plugin",
            "permissions": ["workspace.read", "browser.read"],
        }
        manifest.update(overrides)
        (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
        return folder

    def test_discovery_never_enables_plugin_execution(self):
        self.write_manifest()
        result = self.runtime.discover()
        self.assertFalse(result["execution_enabled"])
        self.assertEqual(result["plugins"][0]["status"], "permissions_required")
        self.assertEqual(result["plugins"][0]["execution"], "disabled_until_isolated_runtime")

    def test_permissions_require_grant_and_can_be_revoked(self):
        self.write_manifest()
        granted = self.runtime.grant("demo-plugin", ["workspace.read"])
        self.assertEqual(granted["granted_permissions"], ["workspace.read"])
        self.assertFalse(granted["execution_enabled"])
        status = self.runtime.discover()["plugins"][0]
        self.assertEqual(status["granted_permissions"], ["workspace.read"])
        self.runtime.revoke("demo-plugin", ["workspace.read"])
        self.assertEqual(self.runtime.discover()["plugins"][0]["granted_permissions"], [])

    def test_manifest_change_requires_permissions_to_be_granted_again(self):
        folder = self.write_manifest()
        self.runtime.grant("demo-plugin", ["workspace.read"])
        path = folder / "plugin.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["description"] = "Changed after approval"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        status = self.runtime.discover()["plugins"][0]
        self.assertEqual(status["granted_permissions"], [])
        self.assertEqual(status["status"], "permissions_required")

    def test_plugin_cannot_request_unsupported_shell_permission(self):
        self.write_manifest(permissions=["shell.exec"])
        result = self.runtime.discover()
        self.assertEqual(result["plugins"], [])
        self.assertIn("Unsupported permissions", result["errors"][0]["error"])

    def test_plugin_cannot_supply_executable_entrypoint(self):
        self.write_manifest(entrypoint="plugin.py:run")
        result = self.runtime.discover()
        self.assertEqual(result["plugins"], [])
        self.assertIn("unsupported fields", result["errors"][0]["error"])

    def test_plugin_id_must_match_directory(self):
        folder = self.write_manifest(plugin_id="folder-name")
        path = folder / "plugin.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["plugin_id"] = "different-name"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        result = self.runtime.discover()
        self.assertEqual(result["plugins"], [])
        self.assertIn("match its containing directory", result["errors"][0]["error"])


if __name__ == "__main__":
    unittest.main()
