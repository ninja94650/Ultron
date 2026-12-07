"""Assistant chat client backed by ULTRON's unified model gateway."""

from __future__ import annotations

import os
from typing import Any

from core.llm_gateway import GatewayError, GatewayUnavailable, LLMGateway


class LLMUnavailable(RuntimeError):
    """No configured, eligible model provider could answer."""


class ChatLLM:
    """Compatibility facade for the assistant brain; all inference uses LLMGateway."""

    def __init__(self) -> None:
        self.provider = os.getenv("ASSISTANT_PROVIDER", "cloud").strip().lower()
        self.timeout = self._timeout()
        self.gateway = LLMGateway(timeout=self.timeout)
        self.last_route: dict[str, str] = {}

    @staticmethod
    def _timeout() -> float:
        try:
            value = float(os.getenv("ASSISTANT_TIMEOUT_SEC", "60"))
            return value if value > 0 else 60.0
        except (TypeError, ValueError):
            return 60.0

    def _backends(self) -> list[str]:
        """Compatibility helper used by diagnostics and older integrations."""
        return self.gateway.available_providers()

    def available(self) -> bool:
        return bool(self._backends())

    def _mark_down(self, backend: str, seconds: float = 30.0) -> None:
        """Compatibility helper; cooldown is managed centrally by the gateway."""
        self.gateway._mark_down(backend, seconds)

    def chat(
        self,
        messages: list[dict[str, Any]],
        json_mode: bool = True,
        temperature: float = 0.3,
    ) -> str:
        task = ""
        for message in reversed(messages):
            if message.get("role") == "user":
                task = str(message.get("content", ""))
                break
        try:
            result = self.gateway.complete(
                messages,
                task=task,
                json_mode=json_mode,
                temperature=temperature,
            )
        except GatewayError as exc:
            raise LLMUnavailable(str(exc)) from None
        self.last_route = {
            "provider": str(result.get("provider", "")),
            "model": str(result.get("model", "")),
            "local": str(bool(result.get("local", False))).lower(),
        }
        return str(result.get("content", "")).strip()


__all__ = ["ChatLLM", "LLMUnavailable", "GatewayUnavailable"]
