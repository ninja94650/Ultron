import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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

    def write_wasm_manifest(self):
        module = b"\x00asm\x01\x00\x00\x00"
        digest = hashlib.sha256(module).hexdigest()
        folder = self.write_manifest(permissions=["compute"], module="plugin.wasm", module_sha256=digest)
        (folder / "plugin.wasm").write_bytes(module)
        return folder

    def test_discovery_keeps_non_wasm_plugins_metadata_only(self):
        self.write_manifest()
        result = self.runtime.discover()
        self.assertFalse(result["execution_enabled"])
        self.assertEqual(result["plugins"][0]["status"], "permissions_required")
        self.assertEqual(result["plugins"][0]["execution"], "metadata_only")

    def test_permissions_require_grant_and_can_be_revoked(self):
        self.write_manifest()
        granted = self.runtime.grant("demo-plugin", ["workspace.read"])
        self.assertEqual(granted["granted_permissions"], ["workspace.read"])
        self.assertEqual(granted["execution"], "metadata_only")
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

    def test_wasm_module_must_match_its_sha256(self):
        folder = self.write_wasm_manifest()
        (folder / "plugin.wasm").write_bytes(b"\x00asm\x01\x00\x00\x01")
        result = self.runtime.discover()
        self.assertEqual(result["plugins"], [])
        self.assertIn("SHA-256 does not match", result["errors"][0]["error"])

    def test_wasm_compute_plugin_requires_grant_and_worker_runtime(self):
        self.write_wasm_manifest()
        with (
            patch.dict("os.environ", {"ULTRON_PLUGINS_ENABLED": "true"}),
            patch("tools.plugin_runtime.importlib.util.find_spec", return_value=object()),
        ):
            self.assertEqual(self.runtime.discover()["plugins"][0]["execution"], "permission_required")
            self.runtime.grant("demo-plugin", ["compute"])
            self.assertEqual(self.runtime.discover()["plugins"][0]["execution"], "ready")

    def test_wasm_grant_is_invalidated_when_module_changes(self):
        folder = self.write_wasm_manifest()
        self.runtime.grant("demo-plugin", ["compute"])
        module = b"\x00asm\x01\x00\x00\x01"
        (folder / "plugin.wasm").write_bytes(module)
        path = folder / "plugin.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["module_sha256"] = hashlib.sha256(module).hexdigest()
        path.write_text(json.dumps(manifest), encoding="utf-8")
        with patch("tools.plugin_runtime.importlib.util.find_spec", return_value=object()):
            status = self.runtime.discover()["plugins"][0]
        self.assertEqual(status["granted_permissions"], [])
        self.assertEqual(status["execution"], "permission_required")

    def test_real_wasi_module_runs_without_host_filesystem_or_network(self):
        try:
            import wasmtime
        except ImportError:
            self.skipTest("Install the optional plugins extra to run WASI integration tests.")
        wat = r"""
        (module
          (import "wasi_snapshot_preview1" "fd_write"
            (func $fd_write (param i32 i32 i32 i32) (result i32)))
          (memory (export "memory") 1)
          (data (i32.const 0) "{\"ok\":true}")
          (func (export "_start")
            (i32.store (i32.const 16) (i32.const 0))
            (i32.store (i32.const 20) (i32.const 11))
            (i32.store (i32.const 24) (i32.const 0))
            (drop (call $fd_write (i32.const 1) (i32.const 16) (i32.const 1) (i32.const 24)))
          )
        )
        """
        module = wasmtime.wat2wasm(wat)
        digest = hashlib.sha256(module).hexdigest()
        folder = self.write_manifest(permissions=["compute"], module="plugin.wasm", module_sha256=digest)
        (folder / "plugin.wasm").write_bytes(module)
        with patch.dict("os.environ", {"ULTRON_PLUGINS_ENABLED": "true"}):
            self.runtime.grant("demo-plugin", ["compute"])
            result = self.runtime.run("demo-plugin", {"task": "test"})
        self.assertEqual(result["result"], {"ok": True})
        self.assertEqual(result["sandbox"], "wasi-no-preopens-no-network")

    def test_run_uses_disposable_worker_and_json_io(self):
        self.write_wasm_manifest()
        self.runtime.grant("demo-plugin", ["compute"])
        def fake_run(command, cwd, _env):
            assert Path(cwd).is_dir()
            Path(command[5]).write_text('{"answer":42}', encoding="utf-8")
            return SimpleNamespace(returncode=0)
        with (
            patch.dict("os.environ", {"ULTRON_PLUGINS_ENABLED": "true"}),
            patch("tools.plugin_runtime.importlib.util.find_spec", return_value=object()),
            patch("tools.plugin_runtime._run_worker_process", side_effect=fake_run) as run,
        ):
            result = self.runtime.run("demo-plugin", {"question": "life"})
        self.assertEqual(result["result"], {"answer": 42})
        self.assertEqual(result["sandbox"], "wasi-no-preopens-no-network")
        command = run.call_args.args[0]
        self.assertEqual(command[1], "-I")
        self.assertTrue(Path(run.call_args.args[1]).name.startswith("ultron-plugin-"))
        self.assertNotIn("PYTHONPATH", run.call_args.args[2])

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
