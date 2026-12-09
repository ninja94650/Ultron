from pathlib import Path
import unittest
import tempfile
import xml.etree.ElementTree as ET

from core.mission_control.runner import WindowsSandboxRunner


class SandboxRunnerTests(unittest.TestCase):
    def test_runner_fails_closed_without_explicit_windows_sandbox(self):
        result = WindowsSandboxRunner().run(Path.cwd(), ["python", "-c", "print('must not run on host')"])
        self.assertEqual(result.status, "unavailable")
        self.assertIn("no host execution fallback", result.reason)

    def test_runner_rejects_invalid_command(self):
        result = WindowsSandboxRunner().run(Path.cwd(), [])
        self.assertEqual(result.status, "denied")

    def test_workspace_snapshot_excludes_common_secret_and_git_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            target = Path(temp) / "copy"
            source.mkdir()
            (source / ".env").write_text("TOKEN=must-not-copy")
            (source / ".git").mkdir()
            (source / ".git" / "config").write_text("private")
            (source / "app.py").write_text("print('safe')")
            WindowsSandboxRunner._copy_workspace(source, target)
            self.assertTrue((target / "app.py").exists())
            self.assertFalse((target / ".env").exists())
            self.assertFalse((target / ".git").exists())

    def test_sandbox_config_disables_network_and_maps_private_workspace_copy(self):
        runner = WindowsSandboxRunner()
        config = runner._make_config(Path("C:/temp/work"), Path("C:/temp/out"), ["python", "-m", "pytest"])
        root = ET.fromstring(config)
        self.assertEqual(root.findtext("Networking"), "Disable")
        self.assertEqual(root.findtext("ClipboardRedirection"), "Disable")
        mapped = root.findall("./MappedFolders/MappedFolder")
        self.assertEqual(len(mapped), 2)
        self.assertEqual(mapped[0].findtext("ReadOnly"), "false")
        self.assertIn("EncodedCommand", root.findtext("./LogonCommand/Command"))


if __name__ == "__main__":
    unittest.main()
