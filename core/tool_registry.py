"""Capability registry: all tools must publish a policy before they can execute."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Callable

from core.guardian import ToolPolicy


class ExecutionStopped(RuntimeError):
    """Raised when the global STOP signal is observed."""


@dataclass
class ExecutionContext:
    action_id: str
    stop_event: threading.Event

    def checkpoint(self) -> None:
        if self.stop_event.is_set():
            raise ExecutionStopped("ULTRON STOP requested; action cancelled.")


ToolHandler = Callable[[dict[str, Any], ExecutionContext], Any]


@dataclass(frozen=True)
class RegisteredTool:
    policy: ToolPolicy
    handler: ToolHandler


class ToolRegistry:
    """Thread-safe registry with duplicate rejection and no dynamic code loading."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}
        self._lock = threading.RLock()

    def register(self, policy: ToolPolicy, handler: ToolHandler) -> None:
        if not policy.tool_id or not policy.tool_id.replace(".", "").replace("_", "").replace("-", "").isalnum():
            raise ValueError("Tool IDs must be stable, namespaced identifiers.")
        with self._lock:
            if policy.tool_id in self._tools:
                raise ValueError(f"Tool already registered: {policy.tool_id}")
            self._tools[policy.tool_id] = RegisteredTool(policy=policy, handler=handler)

    def get(self, tool_id: str) -> RegisteredTool:
        with self._lock:
            try:
                return self._tools[tool_id]
            except KeyError as exc:
                raise KeyError(f"Unregistered tool: {tool_id}") from exc

    def list_policies(self) -> list[ToolPolicy]:
        with self._lock:
            return [item.policy for item in self._tools.values()]

    def execute(self, tool_id: str, arguments: dict[str, Any], context: ExecutionContext) -> Any:
        registered = self.get(tool_id)
        context.checkpoint()
        return registered.handler(arguments, context)
