"""Adaptive 4-level ModelRouter for ULTRON.

Levels:
  1 — Deterministic execution (no LLM call: math, time, system queries, known commands)
  2 — Lightweight intelligence (intent classification, short replies, routine summaries)
  3 — Advanced reasoning (architecture, planning, multi-step debugging)
  4 — Specialist processing (vision, coding, OCR, security analysis, research)

Supports local Ollama, optional OpenAI-compatible cloud fallback, capability
detection, circuit breakers, context-window budgeting, session reuse, and caching.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from core.resource_manager import ResourceManager

try:
    from ollama import Client as OllamaClient
except ImportError:  # pragma: no cover
    OllamaClient = None  # type: ignore[assignment]

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover
    OpenAI = None  # type: ignore[assignment]

log = logging.getLogger(__name__)


class IntelligenceLevel(IntEnum):
    DETERMINISTIC = 1
    LIGHTWEIGHT = 2
    REASONING = 3
    SPECIALIST = 4


@dataclass(frozen=True)
class ModelCapabilities:
    name: str
    provider: str  # "deterministic" | "ollama" | "cloud"
    level: IntelligenceLevel
    context_window: int = 8192
    supports_json: bool = True
    supports_vision: bool = False
    supports_coding: bool = False
    supports_tools: bool = True


@dataclass(frozen=True)
class RouteDecision:
    level: IntelligenceLevel
    provider: str
    model: str
    capabilities: ModelCapabilities
    reason: str


class ModelRouter:
    """Selects the minimum sufficient intelligence and provider for each task."""

    def __init__(self, resource_manager: ResourceManager | None = None) -> None:
        self.resources = resource_manager or ResourceManager()
        self.provider_pref = os.getenv("ASSISTANT_PROVIDER", "auto").strip().lower()
        self.ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434").strip()
        self.cloud_key = os.getenv("CLOUD_API_KEY", "").strip()
        self.cloud_url = os.getenv("CLOUD_BASE_URL", "https://api.openai.com/v1").strip()
        self.groq_key = os.getenv("GROQ_API_KEY", "").strip()
        self.groq_url = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").strip()
        self.allow_provider_failover = os.getenv("ULTRON_ALLOW_PROVIDER_FAILOVER", "false").strip().lower() in (
            "1", "true", "yes", "on"
        )
        self.timeout = float(os.getenv("ULTRON_MODEL_TIMEOUT_SEC", "60"))

        self.models = {
            IntelligenceLevel.LIGHTWEIGHT: os.getenv("OLLAMA_FAST_MODEL", os.getenv("OLLAMA_CHAT_MODEL", "qwen2.5:7b-instruct")).strip(),
            IntelligenceLevel.REASONING: os.getenv("OLLAMA_REASONING_MODEL", os.getenv("OLLAMA_CHAT_MODEL", "qwen2.5:7b-instruct")).strip(),
            IntelligenceLevel.SPECIALIST: os.getenv("OLLAMA_CODE_MODEL", os.getenv("OLLAMA_CHAT_MODEL", "qwen2.5:7b-instruct")).strip(),
            "vision": os.getenv("OLLAMA_VISION_MODEL", "qwen2.5vl:7b").strip(),
            "cloud_fast": os.getenv("CLOUD_FAST_MODEL", os.getenv("CLOUD_CHAT_MODEL", "gpt-4o-mini")).strip(),
            "cloud_reasoning": os.getenv("CLOUD_REASONING_MODEL", os.getenv("CLOUD_CHAT_MODEL", "gpt-4o-mini")).strip(),
            "groq_chat": os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-20b").strip(),
        }
        self._down_until: dict[str, float] = {}
        self._ollama_installed_cache: list[str] | None = None

    # ------------------------------------------------------------------ routing
    def classify_level(
        self,
        task: str,
        *,
        needs_vision: bool = False,
        needs_coding: bool = False,
        needs_security: bool = False,
        deterministic_ok: bool = False,
    ) -> IntelligenceLevel:
        if deterministic_ok:
            return IntelligenceLevel.DETERMINISTIC
        if needs_vision or needs_coding or needs_security:
            return IntelligenceLevel.SPECIALIST
        lower = task.lower()
        if any(k in lower for k in ("architect", "plan", "debug", "root cause", "design", "refactor", "security")):
            return IntelligenceLevel.REASONING
        if any(k in lower for k in ("code", "implement", "ocr", "screenshot", "vision", "audit")):
            return IntelligenceLevel.SPECIALIST
        return IntelligenceLevel.LIGHTWEIGHT

    def _available_providers(self) -> list[str]:
        now = time.monotonic()
        providers: list[str] = []
        if self.provider_pref in ("auto", "ollama") and OllamaClient is not None:
            if self._down_until.get("ollama", 0.0) <= now:
                providers.append("ollama")
        if self.provider_pref in ("auto", "cloud") and OpenAI is not None and self.cloud_key:
            if self._down_until.get("cloud", 0.0) <= now:
                providers.append("cloud")
        if (
            self.provider_pref in ("auto", "cloud")
            and OpenAI is not None
            and self.groq_key
            and (not self.cloud_key or self.allow_provider_failover)
        ):
            if self._down_until.get("groq", 0.0) <= now:
                providers.append("groq")
        return providers

    def detect_capabilities(self, provider: str, model: str, level: IntelligenceLevel, *, vision: bool = False) -> ModelCapabilities:
        ctx = int(os.getenv("ULTRON_CONTEXT_WINDOW", "8192"))
        is_vision = vision or ("vl" in model.lower()) or ("4o" in model.lower())
        is_coding = ("coder" in model.lower()) or ("code" in model.lower()) or level == IntelligenceLevel.SPECIALIST
        return ModelCapabilities(
            name=model,
            provider=provider,
            level=level,
            context_window=ctx,
            supports_json=True,
            supports_vision=is_vision,
            supports_coding=is_coding,
            supports_tools=True,
        )

    def select(
        self,
        task: str,
        *,
        level: IntelligenceLevel | None = None,
        needs_vision: bool = False,
        needs_coding: bool = False,
        needs_security: bool = False,
        deterministic_ok: bool = False,
    ) -> RouteDecision:
        chosen_level = level or self.classify_level(
            task,
            needs_vision=needs_vision,
            needs_coding=needs_coding,
            needs_security=needs_security,
            deterministic_ok=deterministic_ok,
        )
        if chosen_level == IntelligenceLevel.DETERMINISTIC:
            caps = ModelCapabilities(
                name="deterministic",
                provider="deterministic",
                level=IntelligenceLevel.DETERMINISTIC,
                context_window=0,
                supports_json=True,
                supports_tools=False,
            )
            return RouteDecision(chosen_level, "deterministic", "deterministic", caps, "Level 1 deterministic execution")

        # On low memory, prefer lightweight local or cloud if available
        if self.resources.is_low_memory() and chosen_level == IntelligenceLevel.REASONING:
            chosen_level = IntelligenceLevel.LIGHTWEIGHT

        providers = self._available_providers()
        if not providers:
            caps = ModelCapabilities("fallback", "deterministic", IntelligenceLevel.DETERMINISTIC, 0)
            return RouteDecision(IntelligenceLevel.DETERMINISTIC, "deterministic", "fallback", caps, "No LLM provider available; falling back to deterministic")

        provider = providers[0]
        if provider == "ollama":
            model = self.models["vision"] if needs_vision else self.models[chosen_level]
        elif provider == "cloud":
            model = self.models["cloud_reasoning"] if chosen_level >= IntelligenceLevel.REASONING else self.models["cloud_fast"]
        else:
            model = self.models["groq_chat"]

        caps = self.detect_capabilities(provider, model, chosen_level, vision=needs_vision)
        return RouteDecision(chosen_level, provider, model, caps, f"Level {int(chosen_level)} via {provider}:{model}")

    # -------------------------------------------------------- context & caching
    @staticmethod
    def estimate_tokens(messages: list[dict[str, Any]]) -> int:
        return sum(max(1, len(str(m.get("content", ""))) // 4) for m in messages)

    def trim_messages(self, messages: list[dict[str, Any]], max_tokens: int) -> list[dict[str, Any]]:
        if max_tokens <= 0 or self.estimate_tokens(messages) <= max_tokens:
            return list(messages)
        system = [m for m in messages if m.get("role") == "system"]
        others = [m for m in messages if m.get("role") != "system"]
        kept: list[dict[str, Any]] = []
        budget = max(256, max_tokens - self.estimate_tokens(system))
        used = 0
        for msg in reversed(others):
            cost = max(1, len(str(msg.get("content", ""))) // 4)
            if used + cost > budget and kept:
                break
            kept.append(msg)
            used += cost
        return system + list(reversed(kept))

    def _get_session(self, provider: str) -> Any:
        key = f"client:{provider}"
        cached = self.resources.get_model_session(key)
        if cached is not None:
            return cached
        t0 = time.perf_counter()
        if provider == "ollama" and OllamaClient is not None:
            client = OllamaClient(host=self.ollama_host, timeout=self.timeout)
        elif provider == "cloud" and OpenAI is not None and self.cloud_key:
            client = OpenAI(api_key=self.cloud_key, base_url=self.cloud_url, timeout=self.timeout)
        elif provider == "groq" and OpenAI is not None and self.groq_key:
            client = OpenAI(api_key=self.groq_key, base_url=self.groq_url, timeout=self.timeout)
        else:
            return None
        load_ms = (time.perf_counter() - t0) * 1000
        return self.resources.register_model_session(key, provider, session=client, load_time_ms=load_ms)

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        task: str = "",
        level: IntelligenceLevel | None = None,
        json_mode: bool = False,
        temperature: float = 0.2,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """Execute a routed completion with caching, context trimming, and provider fallback."""
        decision = self.select(task or str(messages[-1].get("content", "")) if messages else "", level=level)
        if decision.provider == "deterministic":
            return {"content": "", "provider": "deterministic", "model": "deterministic", "cached": False, "level": 1}

        trimmed = self.trim_messages(messages, max(512, decision.capabilities.context_window // 2))
        cache_key = ""
        if use_cache:
            digest = hashlib.sha256(json.dumps({"m": trimmed, "lvl": int(decision.level), "j": json_mode}, sort_keys=True).encode()).hexdigest()
            cache_key = f"llm:{digest}"
            hit = self.resources.cache.get(cache_key)
            if hit is not None:
                return {**hit, "cached": True}

        errors: list[str] = []
        for provider in self._available_providers():
            if provider == "ollama":
                model = self.models[decision.level]
            elif provider == "cloud":
                model = self.models["cloud_reasoning"]
            else:
                model = self.models["groq_chat"]
            client = self._get_session(provider)
            if client is None:
                continue
            t0 = time.perf_counter()
            try:
                if provider == "ollama":
                    kwargs: dict[str, Any] = {"options": {"temperature": temperature}}
                    if json_mode:
                        kwargs["format"] = "json"
                    resp = client.chat(model=model, messages=trimmed, **kwargs)
                    content = (resp.message.content or "").strip()
                else:
                    kwargs = {"temperature": temperature}
                    if json_mode:
                        kwargs["response_format"] = {"type": "json_object"}
                    resp = client.chat.completions.create(model=model, messages=trimmed, **kwargs)
                    content = (resp.choices[0].message.content or "").strip()
                elapsed_ms = (time.perf_counter() - t0) * 1000
                self.resources.record_latency(f"inference:{provider}", elapsed_ms)
                result = {
                    "content": content,
                    "provider": provider,
                    "model": model,
                    "cached": False,
                    "level": int(decision.level),
                    "latency_ms": round(elapsed_ms, 2),
                }
                if use_cache and cache_key:
                    self.resources.cache.set(cache_key, result)
                return result
            except Exception as exc:
                errors.append(f"{provider}: {exc}")
                self._down_until[provider] = time.monotonic() + 30.0

        raise RuntimeError("; ".join(errors) or "No LLM provider succeeded")

