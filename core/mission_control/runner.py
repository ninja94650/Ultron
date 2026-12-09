"""Fail-closed Windows Sandbox runner for Developer Studio.

Source workspaces are mounted read-only. Only a dedicated temporary output folder
is writable. Networking, clipboard, vGPU and printer redirection are disabled.
Execution is unavailable unless Windows Sandbox is installed and explicitly
enabled by the host; no host-shell fallback exists.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


@dataclass(frozen=True)
class RunnerResult:
    status: str
    exit_code: int | None
    output: str
    elapsed_seconds: float
    reason: str = ""


class WindowsSandboxRunner:
    def __init__(self, timeout_seconds: int = 300, max_output_bytes: int = 128_000) -> None:
        self.timeout_seconds = max(10, min(int(timeout_seconds), 900))
        self.max_output_bytes = max(4096, min(int(max_output_bytes), 512_000))

    @staticmethod
    def available() -> bool:
        if os.name != "nt" or os.getenv("ULTRON_ENABLE_WINDOWS_SANDBOX", "false").lower() != "true":
            return False
        system_sandbox = Path(os.getenv("WINDIR", r"C:\\Windows")) / "System32" / "WindowsSandbox.exe"
        return system_sandbox.is_file() or shutil.which("WindowsSandbox.exe") is not None

    @staticmethod
    def _quote_wsb(value: str) -> str:
        return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

    def _make_config(self, workspace: Path, staging: Path, command: Sequence[str]) -> str:
        # The command is encoded as a JSON argument; no interpolated shell fragments.
        command_json = json.dumps(list(command), ensure_ascii=True)
        encoded = __import__("base64").b64encode(command_json.encode("utf-8")).decode("ascii")
        bootstrap = (
            "$ErrorActionPreference='Stop'; "
            "$argsJson=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + encoded + "')); "
            "$argv=ConvertFrom-Json -AsHashtable $argsJson; "
            "$p=Start-Process -FilePath $argv[0] -ArgumentList @($argv | Select-Object -Skip 1) "
            "-WorkingDirectory 'C:\\workspace' -NoNewWindow -Wait -PassThru; "
            "$p.ExitCode | Set-Content -Encoding ascii 'C:\\output\\exit-code.txt'; "
            "exit 0"
        )
        bootstrap_b64 = __import__("base64").b64encode(bootstrap.encode("utf-16le")).decode("ascii")
        ps_command = "powershell.exe -NoProfile -NonInteractive -EncodedCommand " + bootstrap_b64
        return (
            "<Configuration><VGpu>Disable</VGpu><Networking>Disable</Networking>"
            "<AudioInput>Disable</AudioInput><VideoInput>Disable</VideoInput>"
            "<ClipboardRedirection>Disable</ClipboardRedirection><PrinterRedirection>Disable</PrinterRedirection>"
            "<MappedFolders>"
            f'<MappedFolder><HostFolder>{self._quote_wsb(str(workspace))}</HostFolder><SandboxFolder>C:\\workspace</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>'
            f'<MappedFolder><HostFolder>{self._quote_wsb(str(staging))}</HostFolder><SandboxFolder>C:\\output</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>'
            "</MappedFolders><LogonCommand><Command>" + self._quote_wsb(ps_command) +
            "</Command></LogonCommand></Configuration>"
        )

    def run(self, workspace: str | Path, command: Sequence[str]) -> RunnerResult:
        started = time.monotonic()
        root = Path(workspace).resolve()
        if not root.is_dir() or not command or any(not isinstance(x, str) or not x for x in command):
            return RunnerResult("denied", None, "", 0.0, "Invalid workspace or command")
        if not self.available():
            return RunnerResult(
                "unavailable", None, "", 0.0,
                "Windows Sandbox is unavailable or not explicitly enabled; no host execution fallback is permitted",
            )
        with tempfile.TemporaryDirectory(prefix="ultron-sandbox-") as temp:
            staging = Path(temp).resolve()
            config = staging / "run.wsb"
            config.write_text(self._make_config(root, staging, command), encoding="utf-8")
            try:
                proc = subprocess.Popen(
                    ["WindowsSandbox.exe", str(config)],
                    cwd=str(staging), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, shell=False, close_fds=True,
                )
                try:
                    proc.wait(timeout=self.timeout_seconds)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
                    return RunnerResult("timeout", None, "", time.monotonic() - started, "Sandbox timed out")
                code_file = staging / "exit-code.txt"
                exit_code = int(code_file.read_text(encoding="ascii").strip()) if code_file.exists() else None
                output_file = staging / "stdout.txt"
                output = output_file.read_bytes()[: self.max_output_bytes].decode("utf-8", "replace") if output_file.exists() else ""
                return RunnerResult(
                    "completed" if exit_code is not None else "failed",
                    exit_code, output, time.monotonic() - started,
                    "" if exit_code is not None else "Sandbox did not publish an exit code",
                )
            except OSError as exc:
                return RunnerResult("failed", None, "", time.monotonic() - started, type(exc).__name__)
