"""Typed connector invocation boundary with validation, approval and redaction."""
from __future__ import annotations
import hashlib
import ipaddress
import json
import re
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol
from urllib.parse import urlparse
from core.tool_registry import ManifestError, Operation, ToolManifest, validate_value

class GatewayDenied(PermissionError): pass
class InvocationCancelled(RuntimeError): pass

@dataclass(frozen=True)
class Approval:
    tool_id: str
    operation_id: str
    argument_sha256: str
    expires_at: float

@dataclass(frozen=True)
class InvocationContext:
    timeout_seconds: int
    cancel_event: threading.Event
    request_id: str

class ConnectorAdapter(Protocol):
    def invoke(self, operation_id: str, arguments: dict[str, Any], context: InvocationContext) -> dict[str, Any]: ...

def redact(value: Any) -> Any:
    secret_key = re.compile(r"(api[_-]?key|token|secret|password|authorization|cookie|private[_-]?key)", re.I)
    if isinstance(value, dict):
        return {k: "[REDACTED]" if secret_key.search(str(k)) else redact(v) for k,v in value.items()}
    if isinstance(value, list):
        return [redact(x) for x in value]
    if isinstance(value, str):
        value = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", value)
        value = re.sub(r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token)\s*[:=]\s*[^\s,;]+", r"\1=[REDACTED]", value)
        return re.sub(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", "[REDACTED PRIVATE KEY]", value, flags=re.S)
    return value

def assert_safe_https_destination(url: str, allowed_hosts: set[str]) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise GatewayDenied("Only credential-free HTTPS destinations are permitted")
    host = parsed.hostname.lower().rstrip(".")
    if host not in {h.lower().rstrip(".") for h in allowed_hosts}:
        raise GatewayDenied("Destination host is not allowlisted")
    try:
        ips = {x[4][0] for x in socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)}
    except OSError:
        raise GatewayDenied("Destination DNS resolution failed") from None
    if not ips or any(not ipaddress.ip_address(x.split("%",1)[0]).is_global for x in ips):
        raise GatewayDenied("Private, loopback, link-local and reserved destinations are blocked")
    return host

class ConnectorGateway:
    """Only registered, enabled and policy-approved adapters can be invoked."""
    def __init__(self, audit: Callable[[dict[str, Any]], None] | None = None,
                 max_request_bytes: int = 1_048_576, max_response_bytes: int = 2_097_152):
        self._adapters: dict[str, ConnectorAdapter] = {}
        self._enabled: set[str] = set()
        self._approvals: dict[str, Approval] = {}
        self._audit = audit or (lambda _event: None)
        self._max_request_bytes, self._max_response_bytes = max_request_bytes, max_response_bytes
        self._lock = threading.Lock()
    def attach_adapter(self, tool_id: str, adapter: ConnectorAdapter) -> None:
        if tool_id in self._adapters: raise ValueError("Adapter already attached")
        self._adapters[tool_id] = adapter
    def enable(self, tool_id: str, *, user_confirmed: bool) -> None:
        if not user_confirmed: raise GatewayDenied("Explicit user confirmation required")
        if tool_id not in self._adapters: raise GatewayDenied("No reviewed adapter installed")
        self._enabled.add(tool_id)
    def disable(self, tool_id: str) -> None:
        self._enabled.discard(tool_id)
        with self._lock:
            self._approvals = {k:v for k,v in self._approvals.items() if v.tool_id != tool_id}
    @staticmethod
    def _digest(args: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(args,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    @staticmethod
    def _validate(op: Operation, args: dict[str, Any]) -> None:
        validate_value(args, op.input_schema, "input")
    def issue_approval(self, manifest: ToolManifest, operation: Operation, arguments: dict[str, Any],
                       *, user_confirmed: bool, ttl_seconds: int = 60) -> str:
        if not user_confirmed: raise GatewayDenied("Approval requires explicit confirmation")
        if operation.risk_tier >= 4: raise GatewayDenied("Tier 4 prohibited in zero-spend mode")
        self._validate(operation, arguments)
        digest = self._digest(arguments)
        token = hashlib.sha256(f"{manifest.tool_id}:{operation.operation_id}:{digest}:{time.time_ns()}".encode()).hexdigest()
        self._approvals[token] = Approval(manifest.tool_id, operation.operation_id, digest,
                                          time.time()+max(1,min(ttl_seconds,120)))
        return token
    def invoke(self, manifest: ToolManifest, operation_id: str, arguments: dict[str, Any],
               *, approval_token: str | None = None, timeout_seconds: int = 15,
               cancel_event: threading.Event | None = None) -> dict[str, Any]:
        start = time.monotonic()
        event = cancel_event or threading.Event()
        request_id = hashlib.sha256(f"{time.time_ns()}:{manifest.tool_id}".encode()).hexdigest()[:16]
        try:
            if manifest.tool_id not in self._enabled: raise GatewayDenied("Connector is disabled")
            adapter = self._adapters.get(manifest.tool_id)
            if adapter is None: raise GatewayDenied("No adapter installed")
            op = next((x for x in manifest.operations if x.operation_id == operation_id), None)
            if op is None: raise GatewayDenied("Operation is not declared")
            self._validate(op, arguments)
            if len(json.dumps(arguments,separators=(",",":"),ensure_ascii=False).encode()) > self._max_request_bytes:
                raise GatewayDenied("Request exceeds size limit")
            if op.risk_tier >= 2 or op.requires_fresh_approval:
                approval = self._approvals.pop(approval_token or "", None)
                if not approval or approval.tool_id != manifest.tool_id or approval.operation_id != operation_id or approval.expires_at < time.time() or approval.argument_sha256 != self._digest(arguments):
                    raise GatewayDenied("Fresh approval for these exact arguments is required")
            if op.risk_tier >= 4: raise GatewayDenied("Tier 4 blocked in zero-spend mode")
            if event.is_set(): raise InvocationCancelled("Cancelled before start")
            context = InvocationContext(max(1,min(int(timeout_seconds),120)),event,request_id)
            result = adapter.invoke(operation_id,arguments,context)
            if event.is_set(): raise InvocationCancelled("Invocation cancelled")
            if not isinstance(result,dict): raise GatewayDenied("Adapter must return a JSON object")
            validate_value(result,op.output_schema,"output")
            if len(json.dumps(result,separators=(",",":"),ensure_ascii=False).encode()) > self._max_response_bytes:
                raise GatewayDenied("Response exceeds size limit")
            self._audit({"request_id":request_id,"tool_id":manifest.tool_id,"operation_id":operation_id,
                "decision":"allow","outcome":"success","duration_ms":round((time.monotonic()-start)*1000),
                "data_categories":list(op.data_categories),"payload":"redacted"})
            return redact(result)
        except Exception as exc:
            self._audit({"request_id":request_id,"tool_id":manifest.tool_id,"operation_id":operation_id,
                         "decision":"deny_or_error","error_type":type(exc).__name__})
            if isinstance(exc,(GatewayDenied,InvocationCancelled,ManifestError)): raise
            raise RuntimeError(f"Connector invocation failed ({type(exc).__name__})") from None
