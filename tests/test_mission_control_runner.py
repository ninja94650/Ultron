from pathlib import Path
import xml.etree.ElementTree as ET

from core.mission_control.runner import WindowsSandboxRunner


def test_runner_fails_closed_without_explicit_windows_sandbox():
    runner = WindowsSandboxRunner()
    result = runner.run(Path.cwd(), ["python", "-c", "print('must not run on host')"])
    assert result.status == "unavailable"
    assert "no host execution fallback" in result.reason


def test_runner_rejects_invalid_command():
    result = WindowsSandboxRunner().run(Path.cwd(), [])
    assert result.status == "denied"


def test_sandbox_config_disables_network_and_maps_private_workspace_copy():
    runner = WindowsSandboxRunner()
    config = runner._make_config(Path("C:/temp/work"), Path("C:/temp/out"), ["python", "-m", "pytest"])
    root = ET.fromstring(config)
    assert root.findtext("Networking") == "Disable"
    assert root.findtext("ClipboardRedirection") == "Disable"
    mapped = root.findall("./MappedFolders/MappedFolder")
    assert len(mapped) == 2
    assert mapped[0].findtext("ReadOnly") == "false"
    assert "EncodedCommand" in root.findtext("./LogonCommand/Command")
