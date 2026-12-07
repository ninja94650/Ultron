"""Manifest-only plugin registry and explicit permission grants.

This module intentionally does not import or execute plugin code. It establishes the
manifest, discovery, and permission boundary for a future isolated worker runtime.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from core.config import PROJECT_ROOT, data_dir

_PLUGIN_ID = re.compile(r"^[a-z][a-z0-9_-]{1,47}$")
_ALLOWED_PERMISSIONS = {
    "browser.read",
    "browser.interact",
    "workspace.read",
    "workspace.write",
    "system.status",
    "notifications",
}
_MAX_MANIFEST_BYTES = 64 * 1024
_ALLOWED_FIELDS = {"schema_version", "plugin_id", "name", "version", "description", "permissions"}


class PluginRuntime:
    """Discover declarative plugin manifests and persist user-approved permission grants."""

    def __init__(self, plugin_dir: Path | None = None, grants_path: Path | None = None) -> None:
        self.plugin_dir = plugin_dir or PROJECT_ROOT / "plugins"
        self.grants_path = grants_path or data_dir() / "plugin_permissions.json"

    @staticmethod
    def allowed_permissions() -> set[str]:
        return set(_ALLOWED_PERMISSIONS)

    def _load_grants(self) -> dict[str, dict[str, Any]]:
        if not self.grants_path.exists():
            return {}
        try:
            data = json.loads(self.grants_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError("Plugin permission store is unreadable; refusing to modify grants.") from exc
        if not isinstance(data, dict):
            raise RuntimeError("Plugin permission store has an invalid structure.")
        clean: dict[str, dict[str, Any]] = {}
        for plugin_id, permissions in data.items():
            if not _PLUGIN_ID.fullmatch(str(plugin_id)) or not isinstance(permissions, dict):
                raise RuntimeError("Plugin permission store contains invalid entries.")
            fingerprint = permissions.get("manifest_sha256")
            values = permissions.get("permissions")
            if not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
                raise RuntimeError("Plugin permission store contains an invalid manifest fingerprint.")
            if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
                raise RuntimeError("Plugin permission store contains invalid permission values.")
            if any(item not in _ALLOWED_PERMISSIONS for item in values):
                raise RuntimeError("Plugin permission store contains an unsupported permission.")
            clean[str(plugin_id)] = {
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
        return {
            "plugin_id": plugin_id,
            "name": data["name"].strip(),
            "version": data["version"].strip(),
            "description": data["description"].strip(),
            "requested_permissions": sorted(requested),
            "manifest_sha256": hashlib.sha256(raw_manifest).hexdigest(),
        }

    def discover(self) -> dict[str, Any]:
        """List valid declarative manifests and invalid entries without executing plugin code."""
        grants = self._load_grants()
        plugins: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        if not self.plugin_dir.exists():
            return {"plugins": plugins, "errors": errors, "execution_enabled": False}
        if self.plugin_dir.is_symlink() or not self.plugin_dir.is_dir():
            raise RuntimeError("Plugin directory must be a real directory, not a symlink.")
        for folder in sorted(self.plugin_dir.iterdir(), key=lambda item: item.name.lower()):
            if folder.name.startswith("."):
                continue
            if not folder.is_dir():
                continue
            try:
                manifest = self._manifest(folder)
                stored = grants.get(manifest["plugin_id"], {})
                if stored.get("manifest_sha256") != manifest["manifest_sha256"]:
                    stored = {}
                granted = sorted(set(stored.get("permissions", [])) & set(manifest["requested_permissions"]))
                missing = sorted(set(manifest["requested_permissions"]) - set(granted))
                plugins.append({
                    **manifest,
                    "granted_permissions": granted,
                    "missing_permissions": missing,
                    "status": "permissions_required" if missing else "registered",
                    "execution": "disabled_until_isolated_runtime",
                })
            except ValueError as exc:
                errors.append({"entry": folder.name[:80], "error": str(exc)[:240]})
        return {"plugins": plugins, "errors": errors, "execution_enabled": False}

    def grant(self, plugin_id: str, permissions: list[str]) -> dict[str, Any]:
        """Add explicitly approved permissions for one valid manifest."""
        if not isinstance(plugin_id, str) or not _PLUGIN_ID.fullmatch(plugin_id):
            raise ValueError("Invalid plugin identifier.")
        record = next(
            (item for item in self.discover()["plugins"] if item["plugin_id"] == plugin_id),
            None,
        )
        if record is None:
            raise ValueError("No valid plugin manifest found for that identifier.")
        requested = set(record["requested_permissions"])
        if not isinstance(permissions, list) or any(not isinstance(item, str) for item in permissions):
            raise ValueError("Permissions must be a list of strings.")
        chosen = set(permissions)
        if not chosen or not chosen.issubset(requested):
            raise ValueError("Grant only non-empty permissions declared by this plugin.")
        grants = self._load_grants()
        stored = grants.get(plugin_id, {})
        existing = stored.get("permissions", []) if stored.get("manifest_sha256") == record["manifest_sha256"] else []
        grants[plugin_id] = {
            "manifest_sha256": record["manifest_sha256"],
            "permissions": sorted(set(existing) | chosen),
        }
        self._save_grants(grants)
        return {"plugin_id": plugin_id, "granted_permissions": grants[plugin_id]["permissions"], "execution_enabled": False}

    def revoke(self, plugin_id: str, permissions: list[str] | None = None) -> dict[str, Any]:
        """Revoke selected permissions, or all permissions when the list is omitted."""
        if not isinstance(plugin_id, str) or not _PLUGIN_ID.fullmatch(plugin_id):
            raise ValueError("Invalid plugin identifier.")
        grants = self._load_grants()
        stored = grants.get(plugin_id, {})
        current = set(stored.get("permissions", []))
        if permissions is not None and (not isinstance(permissions, list) or any(not isinstance(item, str) for item in permissions)):
            raise ValueError("Permissions must be a list of strings.")
        remaining = current - set(permissions or current)
        if remaining:
            grants[plugin_id] = {
                "manifest_sha256": stored["manifest_sha256"],
                "permissions": sorted(remaining),
            }
        else:
            grants.pop(plugin_id, None)
        self._save_grants(grants)
        return {"plugin_id": plugin_id, "granted_permissions": sorted(remaining), "execution_enabled": False}

    def _save_grants(self, grants: dict[str, dict[str, Any]]) -> None:
        self.grants_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.grants_path.with_suffix(self.grants_path.suffix + ".tmp")
        payload = json.dumps(grants, ensure_ascii=True, indent=2) + "\n"
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(self.grants_path)


__all__ = ["PluginRuntime"]
