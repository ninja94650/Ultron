"""Checkpointed LangGraph action runner with a Guardian interrupt before risky tools."""

from __future__ import annotations

import logging
from dataclasses import replace
import sqlite3
import threading
from pathlib import Path
from typing import Any, TypedDict

from core.audit_log import AuditLog
from core.config import data_path
from core.guardian import ApprovalKind, GuardianPolicy, OperationMode
from core.tool_registry import ExecutionContext, ExecutionStopped, ToolRegistry

try:
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Command, interrupt
except ImportError as exc:  # pragma: no cover - exercised only in broken installs
    SqliteSaver = None
    END = START = StateGraph = Command = interrupt = None
    _LANGGRAPH_IMPORT_ERROR = exc
else:
    _LANGGRAPH_IMPORT_ERROR = None

log = logging.getLogger(__name__)
_SECRET_TEXT = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|client[_-]?secret|secret)\s*([=:])\s*([^\s,;]+)"
)
_BEARER_TEXT = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{16,}")
_TOKEN_TEXT = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{20,}|gh[pousr]_[A-Za-z0-9_]{20,})\b")
_PRIVATE_KEY_TEXT = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----.*?-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
    re.DOTALL,
)


class ActionState(TypedDict, total=False):
    action_id: str
    tool_id: str
    arguments: dict[str, Any]
    mode: str
    consent_granted: bool
    capability: str | None
    status: str
    result: Any
    error: str


def _redact(value: Any, key: str = "") -> Any:
    normalized_key = key.lower().replace("_", "").replace("-", "")
    sensitive = ("password", "secret", "token", "apikey", "authorization", "credential", "privatekey", "accesskey")
    if any(part in normalized_key for part in sensitive):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): _redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        value = _PRIVATE_KEY_TEXT.sub("[REDACTED PRIVATE KEY]", value)
        value = _SECRET_TEXT.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", value)
        value = _BEARER_TEXT.sub("[REDACTED TOKEN]", value)
        return _TOKEN_TEXT.sub("[REDACTED TOKEN]", value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)


class MissionGraphRuntime:
    """A single local graph runtime with SQLite checkpoints and cooperative STOP."""

    def __init__(
        self,
        registry: ToolRegistry,
        guardian: GuardianPolicy | None = None,
        audit: AuditLog | None = None,
        checkpoint_path: str | Path | None = None,
    ) -> None:
        if SqliteSaver is None:
            raise RuntimeError("LangGraph SQLite checkpointer is unavailable.") from _LANGGRAPH_IMPORT_ERROR
        self.registry = registry
        self.guardian = guardian or GuardianPolicy()
        self.audit = audit or AuditLog()
        self.checkpoint_path = str(checkpoint_path or data_path("mission_checkpoints.sqlite3"))
        Path(self.checkpoint_path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.checkpoint_path, check_same_thread=False)
        self._connection.execute("PRAGMA journal_mode = WAL")
        self._connection.execute("PRAGMA busy_timeout = 10000")
        self._checkpointer = SqliteSaver(self._connection)
        self._checkpointer.setup()
        self._lock = threading.RLock()
        self._stop_events: dict[str, threading.Event] = {}
        self._pending: set[str] = set()
        builder = StateGraph(ActionState)
        builder.add_node("authorize_and_execute", self._authorize_and_execute)
        builder.add_edge(START, "authorize_and_execute")
        builder.add_edge("authorize_and_execute", END)
        self._graph = builder.compile(checkpointer=self._checkpointer)
        self._pending.update(item["action_id"] for item in self.list_pending_approvals())

    @staticmethod
    def _config(action_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": action_id}}

    def _authorize_and_execute(self, state: ActionState) -> ActionState:
        action_id = state["action_id"]
        tool_id = state["tool_id"]
        registered = self.registry.get(tool_id)
        mode = OperationMode(state.get("mode", OperationMode.SAFE.value))
        policy = registered.policy
        decision = self.guardian.evaluate(
            policy,
            mode,
            consent_granted=bool(state.get("consent_granted", False)),
            capability=state.get("capability"),
            max_spend_usd=0,
        )
        if decision.kind is ApprovalKind.TYPED_CONFIRMATION:
            decision = replace(
                decision,
                confirmation_phrase=f"{decision.confirmation_phrase} {action_id[-6:].upper()}",
            )
        self.audit.append(
            "action_policy_evaluated",
            {
                "tool_id": tool_id,
                "risk_tier": int(policy.risk_tier),
                "mode": mode.value,
                "decision": decision.kind.value,
                "reason": decision.reason,
            },
            action_id=action_id,
        )
        if decision.kind is ApprovalKind.BLOCKED:
            self.audit.append("action_blocked", {"tool_id": tool_id, "reason": decision.reason}, action_id=action_id)
            return {"status": "blocked", "error": decision.reason}

        if decision.kind in (ApprovalKind.APPROVAL, ApprovalKind.TYPED_CONFIRMATION):
            self._pending.add(action_id)
            self.audit.append(
                "approval_requested",
                {"tool_id": tool_id, "risk_tier": int(policy.risk_tier), "reason": decision.reason, "description": policy.description, "arguments": _redact(state.get("arguments", {})), "approval_kind": decision.kind.value, "confirmation_phrase": decision.confirmation_phrase},
                action_id=action_id,
            )
            approval = interrupt(
                {
                    "action_id": action_id,
                    "tool_id": tool_id,
                    "description": policy.description,
                    "risk_tier": int(policy.risk_tier),
                    "reason": decision.reason,
                    "arguments": _redact(state.get("arguments", {})),
                    "approval_kind": decision.kind.value,
                    "confirmation_phrase": decision.confirmation_phrase,
                }
            )
            if not isinstance(approval, dict) or not approval.get("approved"):
                self._pending.discard(action_id)
                self.audit.append("approval_denied", {"tool_id": tool_id}, actor="user", action_id=action_id)
                return {"status": "denied", "error": "User denied the action."}
            if not self.guardian.validate_confirmation(decision, approval.get("confirmation")):
                self._pending.discard(action_id)
                self.audit.append("approval_rejected", {"tool_id": tool_id, "reason": "Invalid confirmation"}, actor="guardian", action_id=action_id)
                return {"status": "denied", "error": "Typed confirmation did not match."}
            self.audit.append(
                "approval_granted",
                {"tool_id": tool_id, "risk_tier": int(policy.risk_tier)},
                actor="user",
                action_id=action_id,
            )
            self._pending.discard(action_id)

        stop_event = self._stop_events.setdefault(action_id, threading.Event())
        context = ExecutionContext(action_id=action_id, stop_event=stop_event)
        try:
            context.checkpoint()
            self.audit.append("action_started", {"tool_id": tool_id}, action_id=action_id)
            result = self.registry.execute(tool_id, state.get("arguments", {}), context)
            context.checkpoint()
            self.audit.append("action_completed", {"tool_id": tool_id}, action_id=action_id)
            return {"status": "completed", "result": result}
        except ExecutionStopped as exc:
            self.audit.append("action_cancelled", {"tool_id": tool_id, "reason": str(exc)}, action_id=action_id)
            return {"status": "cancelled", "error": str(exc)}
        except Exception as exc:
            log.error("ULTRON action failed: %s (%s)", action_id, type(exc).__name__)
            self.audit.append(
                "action_failed",
                {"tool_id": tool_id, "error_type": type(exc).__name__},
                action_id=action_id,
            )
            return {"status": "failed", "error": f"Action failed ({type(exc).__name__}). Sensitive exception details were not exposed."}
        finally:
            self._stop_events.pop(action_id, None)

    def start_action(
        self,
        action_id: str,
        tool_id: str,
        arguments: dict[str, Any],
        mode: OperationMode,
        *,
        consent_granted: bool = False,
        capability: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._stop_events[action_id] = threading.Event()
            self.audit.append("action_requested", {"tool_id": tool_id}, actor="user", action_id=action_id)
            result = self._graph.invoke(
                {
                    "action_id": action_id,
                    "tool_id": tool_id,
                    "arguments": arguments,
                    "mode": mode.value,
                    "consent_granted": consent_granted,
                    "capability": capability,
                },
                config=self._config(action_id),
            )
            if result.get("__interrupt__"):
                return {"status": "awaiting_approval", "interrupt": result["__interrupt__"][0].value}
            return {key: result.get(key) for key in ("status", "result", "error") if key in result}

    def list_pending_approvals(self) -> list[dict[str, Any]]:
        events = list(reversed(self.audit.list_events(limit=5000)))
        pending: dict[str, dict[str, Any]] = {}
        terminal = {"approval_granted", "approval_denied", "approval_rejected", "action_cancelled", "action_completed", "action_failed"}
        for event in events:
            action_id = event.get("action_id")
            if not action_id:
                continue
            if event["event_type"] == "approval_requested":
                pending[action_id] = {"action_id": action_id, **event.get("payload", {})}
            elif event["event_type"] in terminal:
                pending.pop(action_id, None)
        return list(pending.values())

    def resume_action(self, action_id: str, *, approved: bool, confirmation: str | None = None) -> dict[str, Any]:
        with self._lock:
            if action_id not in {item["action_id"] for item in self.list_pending_approvals()}:
                raise KeyError(action_id)
            result = self._graph.invoke(
                Command(resume={"approved": approved, "confirmation": confirmation}),
                config=self._config(action_id),
            )
            if result.get("__interrupt__"):
                return {"status": "awaiting_approval", "interrupt": result["__interrupt__"][0].value}
            return {key: result.get(key) for key in ("status", "result", "error") if key in result}

    def stop_all(self) -> dict[str, int]:
        # Signal running tools first. Tool handlers must call context.checkpoint()
        # before each side effect so STOP remains cooperative and predictable.
        pending_ids = [item["action_id"] for item in self.list_pending_approvals()]
        active_count = max(0, len(self._stop_events) - len(pending_ids))
        for event in list(self._stop_events.values()):
            event.set()
        for action_id in pending_ids:
            self.audit.append(
                "action_cancelled",
                {"reason": "Global STOP cancelled the pending approval."},
                actor="user",
                action_id=action_id,
            )
        self._pending.difference_update(pending_ids)
        result = {
            "active_actions_signalled": active_count,
            "pending_approvals_cancelled": len(pending_ids),
        }
        self.audit.append("global_stop", result, actor="user")
        return result

    def close(self) -> None:
        self.stop_all()
        self._connection.close()
