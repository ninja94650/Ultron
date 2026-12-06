"""Small chat-completion client for the ULTRON assistant brain (separate from the mission ModelRouter).

Uses a Google Gemini cloud endpoint first and Groq as a separate free-tier fallback when configured.
Set ``ASSISTANT_PROVIDER=cloud`` to disable Ollama and use only configured online providers.
"""

from __future__ import annotations

import os
import time
from typing import Any

try:
    from ollama import Client as OllamaClient
except ImportError:
    OllamaClient = None  # type: ignore[assignment]

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None  # type: ignore[assignment]


class LLMUnavailable(RuntimeError):
    """No configured language-model backend could answer."""


class ChatLLM:
    def __init__(self) -> None:
        self.provider = os.getenv("ASSISTANT_PROVIDER", "auto").strip().lower()
        self.ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
        self.ollama_model = os.getenv("OLLAMA_CHAT_MODEL", "qwen2.5:7b-instruct").strip()
        self.cloud_key = os.getenv("CLOUD_API_KEY", "").strip()
        self.cloud_url = os.getenv("CLOUD_BASE_URL", "https://api.openai.com/v1").strip()
        self.cloud_model = os.getenv("CLOUD_CHAT_MODEL", "gpt-4o-mini").strip()
        self.groq_key = os.getenv("GROQ_API_KEY", "").strip()
        self.groq_url = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").strip()
        self.groq_model = os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-20b").strip()
        self.allow_provider_failover = os.getenv("ULTRON_ALLOW_PROVIDER_FAILOVER", "false").strip().lower() in (
            "1", "true", "yes", "on"
        )
        self.timeout = float(os.getenv("ASSISTANT_TIMEOUT_SEC", "60"))
        self._down_until: dict[str, float] = {}

    # ------------------------------------------------------------------ --
    def _backends(self) -> list[str]:
        order: list[str] = []
        if self.provider in ("auto", "ollama") and OllamaClient is not None:
            order.append("ollama")
        if self.provider in ("auto", "cloud") and OpenAI is not None and self.cloud_key:
            order.append("cloud")
        if (
            self.provider in ("auto", "cloud")
            and OpenAI is not None
            and self.groq_key
            and (not self.cloud_key or self.allow_provider_failover)
        ):
            order.append("groq")
        return order

    def available(self) -> bool:
        now = time.monotonic()
        return any(self._down_until.get(b, 0.0) <= now for b in self._backends())

    def _mark_down(self, backend: str, seconds: float = 30.0) -> None:
        self._down_until[backend] = time.monotonic() + seconds

    def chat(self, messages: list[dict[str, Any]], json_mode: bool = True, temperature: float = 0.3) -> str:
        errors: list[str] = []
        now = time.monotonic()
        for backend in self._backends():
            if self._down_until.get(backend, 0.0) > now:
                continue
            try:
                if backend == "ollama":
                    return self._chat_ollama(messages, json_mode, temperature)
                if backend == "groq":
                    return self._chat_compatible(
                        self.groq_key, self.groq_url, self.groq_model, messages, json_mode, temperature
                    )
                return self._chat_cloud(messages, json_mode, temperature)
            except Exception as exc:
                errors.append(f"{backend}: {exc}")
                self._mark_down(backend)
        raise LLMUnavailable("; ".join(errors) or "no language-model backend configured")

    def _chat_ollama(self, messages: list[dict[str, Any]], json_mode: bool, temperature: float) -> str:
        client = OllamaClient(host=self.ollama_host, timeout=self.timeout)  # type: ignore[misc]
        kwargs: dict[str, Any] = {"options": {"temperature": temperature}}
        if json_mode:
            kwargs["format"] = "json"
        resp = client.chat(model=self.ollama_model, messages=messages, **kwargs)
        return (resp.message.content or "").strip()

    def _chat_cloud(self, messages: list[dict[str, Any]], json_mode: bool, temperature: float) -> str:
        return self._chat_compatible(
            self.cloud_key, self.cloud_url, self.cloud_model, messages, json_mode, temperature
        )

    def _chat_compatible(
        self,
        api_key: str,
        base_url: str,
        model: str,
        messages: list[dict[str, Any]],
        json_mode: bool,
        temperature: float,
    ) -> str:
        client = OpenAI(api_key=api_key, base_url=base_url, timeout=self.timeout)  # type: ignore[misc]
        kwargs: dict[str, Any] = {"temperature": temperature}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = client.chat.completions.create(model=model, messages=messages, **kwargs)
        return (resp.choices[0].message.content or "").strip()

