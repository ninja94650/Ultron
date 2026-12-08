"""Side-effect-free registry for ULTRON connector manifests."""
from __future__ import annotations
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_HASH = re.compile(r"^[a-f0-9]{64}$")
_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$")

class ManifestError(ValueError):
    """Malformed or unsafe connector manifest."""

@dataclass(frozen=True)
class Operation:
    operation_id: str
    description: str
    risk_tier: int
    capabilities: tuple[str, ...]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    data_categories: tuple[str, ...]
    idempotent: bool
    requires_fresh_approval: bool = False

@dataclass(frozen=True)
class ToolManifest:
    tool_id: str
    name: str
    version: str
    publisher: str
    source: str
    license: str
    package_sha256: str
    transport: str
    endpoints: tuple[str, ...]
    operations: tuple[Operation, ...]
    license_review: str = "pending"
    enabled: bool = False
    lifecycle: str = "quarantined"

def _schema_shape(schema: Any, label: str) -> dict[str, Any]:
    allowed = {"type", "properties", "required", "additionalProperties", "enum", "items"}
    if not isinstance(schema, dict) or set(schema) - allowed:
        raise ManifestError(f"{label} must use supported schema keywords")
    if schema.get("type") not in {"object", "array", "string", "integer", "number", "boolean"}:
        raise ManifestError(f"{label}.type is missing or unsupported")
    if schema["type"] == "object":
        props, required = schema.get("properties", {}), schema.get("required", [])
        if not isinstance(props, dict) or not isinstance(required, list) or not set(required).issubset(props):
            raise ManifestError(f"{label} object properties/required are invalid")
        for key, child in props.items():
            _schema_shape(child, f"{label}.{key}")
    if schema["type"] == "array" and "items" in schema:
        _schema_shape(schema["items"], f"{label}.items")
    return schema

def validate_value(value: Any, schema: dict[str, Any], label: str = "value") -> None:
    kind = schema["type"]
    checks = {
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
    }
    if not checks[kind](value):
        raise ManifestError(f"{label} must be {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ManifestError(f"{label} is not an allowed value")
    if kind == "object":
        props = schema.get("properties", {})
        missing = set(schema.get("required", [])) - set(value)
        extra = set(value) - set(props)
        if missing or (schema.get("additionalProperties", False) is False and extra):
            raise ManifestError(f"{label} has missing or unexpected fields")
        for key, item in value.items():
            if key in props:
                validate_value(item, props[key], f"{label}.{key}")
    if kind == "array" and "items" in schema:
        for i, item in enumerate(value):
            validate_value(item, schema["items"], f"{label}[{i}]")

def parse_manifest(raw: dict[str, Any]) -> ToolManifest:
    if not isinstance(raw, dict) or raw.get("schema_version") != 1:
        raise ManifestError("Unsupported manifest schema_version")
    required = {"tool_id","name","version","publisher","source","license","package_sha256","transport","operations"}
    if required - set(raw):
        raise ManifestError("Manifest missing required fields")
    if not isinstance(raw["tool_id"], str) or not _ID.fullmatch(raw["tool_id"]):
        raise ManifestError("Invalid tool_id")
    if not isinstance(raw["version"], str) or not _VERSION.fullmatch(raw["version"]):
        raise ManifestError("Invalid semantic version")
    if not isinstance(raw["source"], str) or not raw["source"].startswith("https://"):
        raise ManifestError("Connector source must use HTTPS")
    if not isinstance(raw["package_sha256"], str) or not _HASH.fullmatch(raw["package_sha256"]):
        raise ManifestError("package_sha256 must be lowercase SHA-256")
    if raw["transport"] not in {"local_catalog","http_api","mcp","isolated_worker","browser_approved"}:
        raise ManifestError("Unsupported transport")
    endpoints = raw.get("endpoints", [])
    if not isinstance(endpoints, list) or any(not isinstance(x, str) or not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]{1,5})?", x) for x in endpoints):
        raise ManifestError("Invalid endpoint allowlist")
    operations, seen = [], set()
    if not isinstance(raw["operations"], list):
        raise ManifestError("operations must be an array")
    for item in raw["operations"]:
        if not isinstance(item, dict):
            raise ManifestError("Operation must be an object")
        op_id, tier = item.get("operation_id"), item.get("risk_tier")
        if not isinstance(op_id, str) or not _ID.fullmatch(op_id) or op_id in seen:
            raise ManifestError("Invalid or duplicate operation_id")
        if not isinstance(tier, int) or isinstance(tier, bool) or tier not in range(5):
            raise ManifestError(f"Invalid risk tier for {op_id}")
        caps, cats = item.get("capabilities", []), item.get("data_categories", [])
        if not isinstance(caps, list) or any(not isinstance(x, str) for x in caps):
            raise ManifestError("Invalid capabilities")
        if not isinstance(cats, list) or any(x not in {"D0","D1","D2","D3"} for x in cats):
            raise ManifestError("Invalid data categories")
        seen.add(op_id)
        operations.append(Operation(op_id, str(item.get("description","")), tier, tuple(caps),
            _schema_shape(item.get("input_schema"), "input_schema"),
            _schema_shape(item.get("output_schema"), "output_schema"), tuple(cats),
            bool(item.get("idempotent", False)), bool(item.get("requires_fresh_approval", False))))
    if not operations:
        raise ManifestError("At least one operation is required")
    return ToolManifest(raw["tool_id"], str(raw["name"]), raw["version"], str(raw["publisher"]),
        raw["source"], str(raw["license"]), raw["package_sha256"], raw["transport"],
        tuple(endpoints), tuple(operations), raw.get("license_review","pending"))

class ToolRegistry:
    """Metadata-only registry. Registering a manifest never imports connector code."""
    def __init__(self) -> None:
        self._tools: dict[str, ToolManifest] = {}
    def register(self, raw: dict[str, Any]) -> ToolManifest:
        tool = parse_manifest(raw)
        if tool.tool_id in self._tools:
            raise ManifestError(f"Duplicate tool_id: {tool.tool_id}")
        self._tools[tool.tool_id] = tool
        return tool
    def load_directory(self, directory: str | Path) -> list[ToolManifest]:
        loaded = []
        for path in sorted(Path(directory).glob("*.json")):
            try:
                loaded.append(self.register(json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, json.JSONDecodeError) as exc:
                raise ManifestError(f"Cannot load {path.name}: {exc}") from None
        return loaded
    def get(self, tool_id: str) -> ToolManifest:
        if tool_id not in self._tools:
            raise KeyError(f"Unknown connector: {tool_id}")
        return self._tools[tool_id]
    def list_tools(self) -> tuple[ToolManifest, ...]:
        return tuple(self._tools[k] for k in sorted(self._tools))
