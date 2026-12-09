"""Fail-closed disposable Windows Sandbox runner for Developer Studio.

A private copy of the selected workspace is mounted read/write inside Sandbox;
the original host workspace is never mapped. Network, clipboard, audio/video,
vGPU and printer redirection are disabled. No host-shell fallback exists.
"""
from __future__ import annotations

import base64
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
    def _sandbox_executable() -> str | None:
        if os.name != "nt" or os.getenv("ULTRON_ENABLE_WINDOWS_SANDBOX", "false").lower() != "true":
            return None
        system_sandbox = Path(os.getenv("WINDIR", r"C:\Windows")) / "System32" / "WindowsSandbox.exe"
        return str(system_sandbox) if system_sandbox.is_file() else shutil.which("WindowsSandbox.exe")

    @classmethod
    def available(cls) -> bool:
        return cls._sandbox_executable() is not None

    @staticmethod
    def _quote_wsb(value: str) -> str:
        return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

    def _make_config(self, workspace: Path, output: Path, command: Sequence[str]) -> str:
        # JSON -> base64 -> PowerShell EncodedCommand avoids shell interpolation.
        command_json = json.dumps(list(command), ensure_ascii=True)
        encoded = base64.b64encode(command_json.encode("utf-8")).decode("ascii")
        bootstrap = (
            "$ErrorActionPreference='Stop'; "
            "$raw=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + encoded + "')); "
            "$argv=ConvertFrom-Json -AsHashtable $raw; $exe=$argv[0]; "
            "$childArgs=@($argv | Select-Object -Skip 1); "
            "Push-Location 'C:\\workspace'; "
            "try { & $exe @childArgs *> 'C:\\output\\stdout.txt'; $code=$LASTEXITCODE } "
            "catch { $_ | Out-String | Set-Content 'C:\\output\\stdout.txt'; $code=1 } "
            "finally { Pop-Location }; "
            "$code | Set-Content -Encoding ascii 'C:\\output\\exit-code.txt'; shutdown.exe /s /t 0; exit 0"
        )
        bootstrap_b64 = base64.b64encode(bootstrap.encode("utf-16le")).decode("ascii")
        ps_command = "powershell.exe -NoProfile -NonInteractive -EncodedCommand " + bootstrap_b64
        return (
            "<Configuration><VGpu>Disable</VGpu><Networking>Disable</Networking>"
            "<AudioInput>Disable</AudioInput><VideoInput>Disable</VideoInput>"
            "<ClipboardRedirection>Disable</ClipboardRedirection><PrinterRedirection>Disable</PrinterRedirection>"
            "<MappedFolders>"
            f'<MappedFolder><HostFolder>{self._quote_wsb(str(workspace))}</HostFolder><SandboxFolder>C:\\workspace</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>'
            f'<MappedFolder><HostFolder>{self._quote_wsb(str(output))}</HostFolder><SandboxFolder>C:\\output</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>'
            "</MappedFolders><LogonCommand><Command>" + self._quote_wsb(ps_command) +
            "</Command></LogonCommand></Configuration>"
        )

    @staticmethod
    def _copy_workspace(source: Path, destination: Path) -> None:
        count = 0
        total_bytes = 0
        for item in source.rglob("*"):
            if item.is_symlink():
                raise ValueError("Workspace symlinks are not allowed in sandbox snapshots")
            if item.is_file():
                count += 1
                total_bytes += item.stat().st_size
                if count > 50000 or total_bytes > 1024 * 1024 * 1024:
                    raise ValueError("Workspace exceeds sandbox snapshot limits")
        ignored = shutil.ignore_patterns(
            ".git", ".env", ".env.*", ".ssh", "secrets", "credentials",
            "*.pem", "*.key", "*.p12", "*.pfx", "*.kdbx", ".venv", "venv",
        )
        shutil.copytree(source, destination, symlinks=False, ignore=ignored)

    def run(self, workspace: str | Path, command: Sequence[str]) -> RunnerResult:
        started = time.monotonic()
        root = Path(workspace).resolve()
        if not root.is_dir() or not command or any(not isinstance(x, str) or not x for x in command):
            return RunnerResult("denied", None, "", 0.0, "Invalid workspace or command")
        sandbox_exe = self._sandbox_executable()
        if not sandbox_exe:
            return RunnerResult(
                "unavailable", None, "", 0.0,
                "Windows Sandbox is unavailable or not explicitly enabled; no host execution fallback is permitted",
            )
        try:
            with tempfile.TemporaryDirectory(prefix="ultron-sandbox-") as temp:
                staging = Path(temp).resolve()
                working_copy = staging / "workspace"
                output = staging / "output"
                output.mkdir()
                self._copy_workspace(root, working_copy)
                config = staging / "run.wsb"
                config.write_text(self._make_config(working_copy, output, command), encoding="utf-8")
                proc = subprocess.Popen(
                    [sandbox_exe, str(config)],
                    cwd=str(staging), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, shell=False, close_fds=True,
                )
                try:
                    proc.wait(timeout=self.timeout_seconds)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
                    return RunnerResult("timeout", None, "", time.monotonic() - started, "Sandbox timed out")
                code_file = output / "exit-code.txt"
                exit_code = int(code_file.read_text(encoding="ascii").strip()) if code_file.exists() else None
                output_file = output / "stdout.txt"
                result_text = output_file.read_bytes()[: self.max_output_bytes].decode("utf-8", "replace") if output_file.exists() else ""
                return RunnerResult(
                    "completed" if exit_code is not None else "failed",
                    exit_code, result_text, time.monotonic() - started,
                    "" if exit_code is not None else "Sandbox did not publish an exit code",
                )
        except (OSError, ValueError, shutil.Error) as exc:
            return RunnerResult("denied", None, "", time.monotonic() - started, type(exc).__name__)
