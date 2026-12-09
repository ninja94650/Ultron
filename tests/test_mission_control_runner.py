from pathlib import Path

from core.mission_control.runner import WindowsSandboxRunner


def test_runner_fails_closed_without_explicit_windows_sandbox():
    runner = WindowsSandboxRunner()
    result = runner.run(Path.cwd(), ["python", "-c", "print('must not run on host')"])
    assert result.status == "unavailable"
    assert "no host execution fallback" in result.reason


def test_runner_rejects_invalid_command():
    result = WindowsSandboxRunner().run(Path.cwd(), [])
    assert result.status == "denied"
