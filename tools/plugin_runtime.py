"""Manifest validation and bounded WASI plugin execution.

Only WebAssembly command modules are executable. They run in a fresh child process
through Wasmtime's WASI sandbox, with no preopened directories or network interfaces.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from core.config import PROJECT_ROOT, data_dir

_PLUGIN_ID = re.compile(r"^[a-z][a-z0-9_-]{1,47}$")
_ALLOWED_PERMISSIONS = {
    "compute",
    "browser.read",
    "browser.interact",
    "workspace.read",
    "workspace.write",
    "system.status",
    "notifications",
}
_EXECUTABLE_PERMISSIONS = {"compute"}
_MAX_MANIFEST_BYTES = 64 * 1024
_MAX_MODULE_BYTES = 8 * 1024 * 1024
_MAX_INPUT_BYTES = 16 * 1024
_MAX_OUTPUT_BYTES = 16 * 1024
_ALLOWED_FIELDS = {
    "schema_version", "plugin_id", "name", "version", "description",
    "permissions", "module", "module_sha256",
}
_FUEL_LIMIT = 5_000_000
_MEMORY_LIMIT_BYTES = 64 * 1024 * 1024
_RUN_TIMEOUT_SEC = 12


def _run_worker_process(command: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run a worker with platform resource containment; fail closed if Windows job setup fails."""
    if os.name != "nt":
        return subprocess.run(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_RUN_TIMEOUT_SEC,
            check=False,
            text=True,
        )

    import ctypes
    from ctypes import wintypes

    class _IoCounters(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class _BasicLimit(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _ExtendedLimit(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimit),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    class _ThreadEntry32(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ThreadID", wintypes.DWORD),
            ("th32OwnerProcessID", wintypes.DWORD),
            ("tpBasePri", wintypes.LONG),
            ("tpDeltaPri", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
        ]

    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry32)]
    kernel32.Thread32First.restype = wintypes.BOOL
    kernel32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry32)]
    kernel32.Thread32Next.restype = wintypes.BOOL
    kernel32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenThread.restype = wintypes.HANDLE
    kernel32.ResumeThread.argtypes = [wintypes.HANDLE]
    kernel32.ResumeThread.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), "Could not create plugin worker Job Object.")
    process = None
    try:
        limits = _ExtendedLimit()
        limits.BasicLimitInformation.LimitFlags = 0x00000002 | 0x00000008 | 0x00000100 | 0x00000200 | 0x00002000
        limits.BasicLimitInformation.PerProcessUserTimeLimit = 10 * 10_000_000
        limits.BasicLimitInformation.ActiveProcessLimit = 1
        limits.ProcessMemoryLimit = 256 * 1024 * 1024
        limits.JobMemoryLimit = 256 * 1024 * 1024
        if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise OSError(ctypes.get_last_error(), "Could not apply plugin worker Job Object limits.")
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            creationflags=(
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "CREATE_SUSPENDED", 0)
            ),
        )
        process_handle = wintypes.HANDLE(int(process._handle))
        if not kernel32.AssignProcessToJobObject(job, process_handle):
            process.kill()
            process.wait()
            raise OSError(ctypes.get_last_error(), "Could not assign plugin worker to its Job Object; execution blocked.")
        snapshot = kernel32.CreateToolhelp32Snapshot(0x00000004, 0)
        if not snapshot or snapshot == ctypes.c_void_p(-1).value:
            process.kill()
            process.wait()
            raise OSError(ctypes.get_last_error(), "Could not enumerate the suspended plugin worker thread.")
        thread_id = 0
        try:
            entry = _ThreadEntry32()
            entry.dwSize = ctypes.sizeof(entry)
            has_entry = kernel32.Thread32First(snapshot, ctypes.byref(entry))
            while has_entry:
                if entry.th32OwnerProcessID == process.pid:
                    thread_id = entry.th32ThreadID
                    break
                has_entry = kernel32.Thread32Next(snapshot, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snapshot)
        if not thread_id:
            process.kill()
            process.wait()
            raise OSError(ctypes.get_last_error(), "Could not identify the suspended plugin worker thread.")
        thread_handle = kernel32.OpenThread(0x0002, False, thread_id)
        if not thread_handle:
            process.kill()
            process.wait()
            raise OSError(ctypes.get_last_error(), "Could not open the suspended plugin worker thread.")
        try:
            resumed = kernel32.ResumeThread(thread_handle)
        finally:
            kernel32.CloseHandle(thread_handle)
        if resumed == 0xFFFFFFFF:
            process.kill()
            process.wait()
            raise OSError(ctypes.get_last_error(), "Could not start contained plugin worker.")
        deadline = time.monotonic() + _RUN_TIMEOUT_SEC
        output_path = Path(command[5])
        while process.poll() is None:
            if output_path.is_file() and output_path.stat().st_size > _MAX_OUTPUT_BYTES:
                process.kill()
                process.wait()
                raise RuntimeError("WASI plugin exceeded the 16 KB stdout limit; worker terminated.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                process.kill()
                process.wait()
                raise TimeoutError("Plugin exceeded the 12-second worker timeout and was terminated.")
            time.sleep(min(0.02, remaining))
        if output_path.is_file() and output_path.stat().st_size > _MAX_OUTPUT_BYTES:
            raise RuntimeError("WASI plugin exceeded the 16 KB stdout limit.")
        return subprocess.CompletedProcess(command, process.returncode)
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()
        kernel32.CloseHandle(job)


class PluginRuntime:
    """Discover plugins and execute only explicitly granted, validated WASI modules."""

    def __init__(self, plugin_dir: Path | None = None, grants_path: Path | None = None) -> None:
        self.plugin_dir = plugin_dir or PROJECT_ROOT / "plugins"
        self.grants_path = grants_path or data_dir() / "plugin_permissions.json"

    @staticmethod
    def allowed_permissions() -> set[str]:
        return set(_ALLOWED_PERMISSIONS)

    def _plugin_folder(self, plugin_id: str) -> Path:
        if not isinstance(plugin_id, str) or not _PLUGIN_ID.fullmatch(plugin_id):
            raise ValueError("Invalid plugin identifier.")
        if self.plugin_dir.is_symlink() or not self.plugin_dir.is_dir():
            raise ValueError("Plugin root is missing or is a symlink.")
        folder = self.plugin_dir / plugin_id
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Plugin folder is missing or is a symlink.")
        return folder

    @staticmethod
    def _worker_available() -> bool:
        try:
            return importlib.util.find_spec("wasmtime") is not None
        except (ImportError, ValueError):
            return False

    def _load_grants(self) -> dict[str, dict[str, Any]]:
        if self.grants_path.is_symlink():
            raise RuntimeError("Plugin permission store must not be a symlink.")
        if not self.grants_path.exists():
            return {}
        try:
            data = json.loads(self.grants_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Plugin permission store is unreadable; refusing to modify grants.") from exc
        if not isinstance(data, dict):
            raise RuntimeError("Plugin permission store has an invalid structure.")
        clean: dict[str, dict[str, Any]] = {}
        for plugin_id, record in data.items():
            if not isinstance(plugin_id, str) or not _PLUGIN_ID.fullmatch(plugin_id) or not isinstance(record, dict):
                raise RuntimeError("Plugin permission store contains invalid entries.")
            fingerprint = record.get("manifest_sha256")
            values = record.get("permissions")
            if not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
                raise RuntimeError("Plugin permission store contains an invalid manifest fingerprint.")
            if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
                raise RuntimeError("Plugin permission store contains invalid permission values.")
            if any(item not in _ALLOWED_PERMISSIONS for item in values):
                raise RuntimeError("Plugin permission store contains an unsupported permission.")
            clean[plugin_id] = {
                "manifest_sha256": fingerprint,
                "permissions": sorted(set(values)),
            }
        return clean

    def _manifest(self, folder: Path) -> dict[str, Any]:
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Plugin folders must be real directories, not symlinks.")
        manifest_path = folder / "plugin.json"
        if manifest_path.is_symlink() or not manifest_path.is_file():
            raise ValueError("plugin.json is missing or is a symlink.")
        if manifest_path.stat().st_size > _MAX_MANIFEST_BYTES:
            raise ValueError("Plugin manifest exceeds the 64 KB size limit.")
        try:
            raw_manifest = manifest_path.read_bytes()
            data = json.loads(raw_manifest.decode("utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("Plugin manifest is not valid UTF-8 JSON.") from exc
        if not isinstance(data, dict) or set(data) - _ALLOWED_FIELDS:
            raise ValueError("Plugin manifest contains unsupported fields.")
        plugin_id = data.get("plugin_id")
        if not isinstance(plugin_id, str) or not _PLUGIN_ID.fullmatch(plugin_id):
            raise ValueError("plugin_id must be a lowercase identifier (2–48 characters).")
        if plugin_id != folder.name:
            raise ValueError("plugin_id must match its containing directory name.")
        schema_version = data.get("schema_version")
        if isinstance(schema_version, bool) or not isinstance(schema_version, int) or schema_version != 1:
            raise ValueError("Only integer plugin manifest schema_version 1 is supported.")
        for field in ("name", "version", "description"):
            value = data.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > 240:
                raise ValueError(f"{field} must be a non-empty string of at most 240 characters.")
        requested = data.get("permissions", [])
        if not isinstance(requested, list) or any(not isinstance(item, str) for item in requested):
            raise ValueError("permissions must be a list of permission strings.")
        if len(requested) != len(set(requested)):
            raise ValueError("Duplicate permissions are not allowed.")
        unknown = sorted(set(requested) - _ALLOWED_PERMISSIONS)
        if unknown:
            raise ValueError("Unsupported permissions: " + ", ".join(unknown))

        module_name = data.get("module")
        module_digest = data.get("module_sha256")
        module_path: Path | None = None
        if module_name is not None or module_digest is not None:
            if module_name != "plugin.wasm":
                raise ValueError("Executable plugins must use the fixed module path 'plugin.wasm'.")
            if not isinstance(module_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", module_digest):
                raise ValueError("module_sha256 must be a lowercase SHA-256 digest.")
            module_path = folder / "plugin.wasm"
            if module_path.is_symlink() or not module_path.is_file():
                raise ValueError("plugin.wasm is missing or is a symlink.")
            if module_path.stat().st_size > _MAX_MODULE_BYTES:
                raise ValueError("WASM module exceeds the 8 MB size limit.")
            module_bytes = module_path.read_bytes()
            if not module_bytes.startswith(b"\x00asm"):
                raise ValueError("plugin.wasm does not have a valid WebAssembly header.")
            actual_digest = hashlib.sha256(module_bytes).hexdigest()
            if actual_digest != module_digest:
                raise ValueError("WASM module SHA-256 does not match the manifest.")
        else:
            actual_digest = ""

        fingerprint = hashlib.sha256(raw_manifest + actual_digest.encode("ascii")).hexdigest()
        return {
            "plugin_id": plugin_id,
            "name": data["name"].strip(),
            "version": data["version"].strip(),
            "description": data["description"].strip(),
            "requested_permissions": sorted(requested),
            "manifest_sha256": fingerprint,
            "module_available": module_path is not None,
            "module_sha256": actual_digest or None,
            "_module_path": module_path,
            "_folder": folder,
        }

    def _public_record(self, manifest: dict[str, Any], grants: dict[str, dict[str, Any]]) -> dict[str, Any]:
        stored = grants.get(manifest["plugin_id"], {})
        if stored.get("manifest_sha256") != manifest["manifest_sha256"]:
            stored = {}
        granted = sorted(set(stored.get("permissions", [])) & set(manifest["requested_permissions"]))
        missing = sorted(set(manifest["requested_permissions"]) - set(granted))
        unsupported = sorted(set(manifest["requested_permissions"]) - _EXECUTABLE_PERMISSIONS)
        if not manifest["module_available"]:
            execution = "metadata_only"
        elif unsupported:
            execution = "unsupported_capabilities"
        elif "compute" not in granted:
            execution = "permission_required"
        elif os.getenv("ULTRON_PLUGINS_ENABLED", "false").strip().lower() not in {"1", "true", "yes", "on"}:
            execution = "disabled_by_configuration"
        elif not self._worker_available():
            execution = "runtime_missing"
        else:
            execution = "ready"
        return {
            **{key: value for key, value in manifest.items() if not key.startswith("_")},
            "granted_permissions": granted,
            "missing_permissions": missing,
            "status": "permissions_required" if missing else "registered",
            "execution": execution,
        }

    def discover(self) -> dict[str, Any]:
        """List validated plugin manifests without importing plugin code."""
        grants = self._load_grants()
        plugins: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        if not self.plugin_dir.exists():
            return {"plugins": plugins, "errors": errors, "execution_enabled": False}
        if self.plugin_dir.is_symlink() or not self.plugin_dir.is_dir():
            raise RuntimeError("Plugin directory must be a real directory, not a symlink.")
        for folder in sorted(self.plugin_dir.iterdir(), key=lambda item: item.name.lower()):
            if folder.name.startswith(".") or not folder.is_dir():
                continue
            try:
                manifest = self._manifest(folder)
                plugins.append(self._public_record(manifest, grants))
            except (ValueError, OSError) as exc:
                errors.append({"entry": folder.name[:80], "error": str(exc)[:240]})
        return {
            "plugins": plugins,
            "errors": errors,
            "execution_enabled": any(item["execution"] == "ready" for item in plugins),
        }

    def grant(self, plugin_id: str, permissions: list[str]) -> dict[str, Any]:
        """Persist an explicit permission grant bound to the exact manifest and module digest."""
        folder = self._plugin_folder(plugin_id)
        manifest = self._manifest(folder)
        requested = set(manifest["requested_permissions"])
        if not isinstance(permissions, list) or any(not isinstance(item, str) for item in permissions):
            raise ValueError("Permissions must be a list of strings.")
        chosen = set(permissions)
        if not chosen or not chosen.issubset(requested):
            raise ValueError("Grant only non-empty permissions declared by this plugin.")
        if not chosen.issubset(_EXECUTABLE_PERMISSIONS):
            raise ValueError("Only the compute capability can currently be granted; host-resource permissions are not implemented.")
        grants = self._load_grants()
        stored = grants.get(plugin_id, {})
        existing = stored.get("permissions", []) if stored.get("manifest_sha256") == manifest["manifest_sha256"] else []
        grants[plugin_id] = {
            "manifest_sha256": manifest["manifest_sha256"],
            "permissions": sorted(set(existing) | chosen),
        }
        self._save_grants(grants)
        return {
            "plugin_id": plugin_id,
            "granted_permissions": grants[plugin_id]["permissions"],
            "execution": self._public_record(manifest, grants)["execution"],
        }

    def revoke(self, plugin_id: str, permissions: list[str] | None = None) -> dict[str, Any]:
        """Revoke selected permissions, or all permissions when omitted."""
        if not isinstance(plugin_id, str) or not _PLUGIN_ID.fullmatch(plugin_id):
            raise ValueError("Invalid plugin identifier.")
        grants = self._load_grants()
        stored = grants.get(plugin_id, {})
        current = set(stored.get("permissions", []))
        if permissions is not None and (not isinstance(permissions, list) or any(not isinstance(item, str) for item in permissions)):
            raise ValueError("Permissions must be a list of strings.")
        remaining = current - set(permissions or current)
        if remaining:
            grants[plugin_id] = {"manifest_sha256": stored["manifest_sha256"], "permissions": sorted(remaining)}
        else:
            grants.pop(plugin_id, None)
        self._save_grants(grants)
        return {"plugin_id": plugin_id, "granted_permissions": sorted(remaining), "execution_enabled": False}

    def _save_grants(self, grants: dict[str, dict[str, Any]]) -> None:
        self.grants_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix="ultron-plugin-grants-", suffix=".tmp", dir=self.grants_path.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(grants, handle, ensure_ascii=True, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, self.grants_path)
            try:
                self.grants_path.chmod(0o600)
            except OSError:
                pass
        except Exception:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
            raise

    def run(self, plugin_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Run one WASI plugin request in a disposable, capability-free worker process."""
        if not isinstance(payload, dict):
            raise ValueError("Plugin input must be a JSON object.")
        try:
            request = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ValueError("Plugin input must contain JSON-compatible values.") from exc
        if len(request) > _MAX_INPUT_BYTES:
            raise ValueError("Plugin input exceeds the 16 KB limit.")
        folder = self._plugin_folder(plugin_id)
        manifest = self._manifest(folder)
        record = self._public_record(manifest, self._load_grants())
        if record["execution"] != "ready":
            raise PermissionError(f"Plugin is not executable: {record['execution']}.")
        worker = Path(__file__).with_name("plugin_worker.py")
        module_path = manifest["_module_path"]
        if not worker.is_file() or module_path is None:
            raise RuntimeError("Plugin worker or WASM module is missing.")
        with tempfile.TemporaryDirectory(prefix="ultron-plugin-") as temp_name:
            temp = Path(temp_name)
            input_path, output_path, error_path = temp / "input.json", temp / "output.json", temp / "stderr.txt"
            input_path.write_bytes(request)
            module_bytes = module_path.read_bytes()
            if hashlib.sha256(module_bytes).hexdigest() != manifest["module_sha256"]:
                raise RuntimeError("WASM module changed after validation; refusing to execute.")
            isolated_module = temp / "plugin.wasm"
            isolated_module.write_bytes(module_bytes)
            try:
                isolated_module.chmod(0o400)
            except OSError:
                pass
            env = {
                "PATH": os.environ.get("PATH", ""),
                "PYTHONNOUSERSITE": "1",
                "PYTHONHASHSEED": "0",
            }
            for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
                if os.environ.get(key):
                    env[key] = os.environ[key]
            command = [
                sys.executable, "-I", str(worker), str(isolated_module),
                str(input_path), str(output_path), str(error_path), str(_FUEL_LIMIT), str(_MEMORY_LIMIT_BYTES),
            ]
            try:
                completed = _run_worker_process(command, temp, env)
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError("Plugin exceeded the 12-second worker timeout and was terminated.") from exc
            if completed.returncode != 0:
                detail = error_path.read_text(encoding="utf-8", errors="replace")[:1200] if error_path.exists() else ""
                raise RuntimeError("WASI plugin failed: " + (detail or f"worker exit {completed.returncode}"))
            if not output_path.is_file() or output_path.stat().st_size > _MAX_OUTPUT_BYTES:
                raise RuntimeError("WASI plugin returned no output or exceeded the 16 KB output limit.")
            try:
                result = json.loads(output_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise RuntimeError("WASI plugin must return one valid JSON response.") from exc
            if not isinstance(result, dict):
                raise RuntimeError("WASI plugin response must be a JSON object.")
            return {"plugin_id": plugin_id, "result": result, "sandbox": "wasi-no-preopens-no-network"}
