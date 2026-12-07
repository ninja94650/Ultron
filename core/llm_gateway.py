"""Unified cloud/local model gateway with a hard free-only routing policy.

All model-backed features should use this module instead of creating provider
clients directly. Cloud routes are eligible only when their model is explicitly
free (OpenRouter's free-only router or a ':free' model) or is present in the
user-maintained ULTRON_FREE_MODEL_ALLOWLIST.
"""

from __future__ import annotations

import base64
import email.utils
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from core.secret_store import get_secret

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover - optional dependency in minimal installs
    OpenAI = None  # type: ignore[assignment]

try:
    from ollama import Client as OllamaClient
except ImportError:  # pragma: no cover - optional dependency
    OllamaClient = None  # type: ignore[assignment]

log = logging.getLogger(__name__)

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|client[_-]?secret|secret)\s*([=:])\s*([^\s,;]+)"
)
_BEARER_TOKEN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{16,}")
_OPENAI_TOKEN = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")
_GEMINI_TOKEN = re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")
_GITHUB_TOKEN = re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b")
_PRIVATE_KEY = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----.*?-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
    re.DOTALL,
)


class GatewayError(RuntimeError):
    """Base class for safe, user-displayable gateway errors."""


class GatewayUnavailable(GatewayError):
    """No eligible provider could complete the request."""


class GatewayConsentRequired(GatewayError):
    """The selected privacy mode requires explicit cloud consent."""


@dataclass(frozen=True)
class ProviderRoute:
    provider: str
    model: str
    api_key_name: str = ""
    base_url: str = ""
    local: bool = False
    free: bool = True


class LLMGateway:
    """One provider-independent completion interface for ULTRON."""

    def __init__(self, timeout: float | None = None) -> None:
        self.timeout = timeout if timeout is not None else self._positive_float("ULTRON_MODEL_TIMEOUT_SEC", 60.0)
        self._down_until: dict[str, float] = {}
        self._lock = threading.RLock()
        self.last_route: dict[str, str] = {}
        self.privacy_mode = os.getenv("ULTRON_PRIVACY_MODE", "cloud_free_first").strip().lower()
        self.max_spend = os.getenv("ULTRON_MAX_SPEND", "0").strip()
        try:
            self.zero_spend = float(self.max_spend or "0") == 0.0
        except ValueError:
            self.zero_spend = False
        if not self.zero_spend:
            log.error("ULTRON_MAX_SPEND must remain 0; paid inference is disabled.")
        self.allow_local_fallback = self._env_bool("ULTRON_ALLOW_LOCAL_FALLBACK", True)
        self.provider_pref = os.getenv("ASSISTANT_PROVIDER", "cloud").strip().lower()
        self.provider_order = list(dict.fromkeys(
            item.strip().lower()
            for item in os.getenv(
                "ULTRON_PROVIDER_ORDER", "openrouter,gemini,groq,cloud,ollama"
            ).split(",")
            if item.strip()
        ))
        self.free_allowlist = self._parse_allowlist(os.getenv("ULTRON_FREE_MODEL_ALLOWLIST", ""))

    @staticmethod
    def _env_bool(name: str, default: bool) -> bool:
        return os.getenv(name, "true" if default else "false").strip().lower() in {
            "1", "true", "yes", "on"
        }

    @staticmethod
    def _positive_float(name: str, default: float) -> float:
        try:
            value = float(os.getenv(name, str(default)))
        except (TypeError, ValueError):
            return default
        return value if value > 0 else default

    @staticmethod
    def _parse_allowlist(raw: str) -> set[str]:
        return {part.strip().lower() for part in raw.split(",") if part.strip()}

    def _model_is_free(self, provider: str, model: str) -> bool:
        normalized = model.strip().lower()
        if provider == "openrouter" and (normalized == "openrouter/free" or normalized.endswith(":free")):
            return True
        return f"{provider.lower()}:{normalized}" in self.free_allowlist

    @staticmethod
    def _first_env(*names: str) -> str:
        for name in names:
            value = os.getenv(name, "").strip()
            if value:
                return value
        return ""

    def _cloud_route(
        self, provider: str, key_names: tuple[str, ...], base_name: str,
        default_base: str, model_names: tuple[str, ...], default_model: str = "",
    ) -> ProviderRoute | None:
        key_name = ""
        for candidate_name in key_names:
            if get_secret(candidate_name):
                key_name = candidate_name
                break
        model = default_model or self._first_env(*model_names)
        if not key_name or not model or not self._model_is_free(provider, model):
            return None
        base_url = os.getenv(base_name, default_base).strip() or default_base
        parsed = urlparse(base_url)
        loopback_hosts = {"localhost", "127.0.0.1", "::1"}
        if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in loopback_hosts):
            return None
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            return None
        return ProviderRoute(provider=provider, model=model, api_key_name=key_name, base_url=base_url)

    def remote_allowed(self) -> bool:
        if not self.zero_spend or self.privacy_mode == "local_only":
            return False
        if self.privacy_mode == "ask_before_cloud":
            return self._env_bool("ULTRON_CLOUD_CONSENT", False)
        return self.privacy_mode == "cloud_free_first"

    def is_model_free(self, provider: str, model: str) -> bool:
        return self._model_is_free(provider, model) and self.zero_spend

    def _configured_routes(
        self, task: str = "", needs_vision: bool = False, route_mode: str = "default"
    ) -> list[ProviderRoute]:
        if route_mode == "local_only" or self.privacy_mode == "local_only":
            return self._not_cooled(self._local_routes(task=task, needs_vision=needs_vision))
        if route_mode not in ("default", "cloud_only", "local_only"):
            return self._not_cooled(self._local_routes(task=task, needs_vision=needs_vision))
        if not self.zero_spend:
            return []
        if self.privacy_mode not in ("cloud_free_first", "ask_before_cloud"):
            log.warning("Unknown ULTRON_PRIVACY_MODE; refusing remote model routing.")
            return self._not_cooled(self._local_routes(task=task, needs_vision=needs_vision))
        if self.privacy_mode == "ask_before_cloud" and not self._env_bool("ULTRON_CLOUD_CONSENT", False):
            # No UI consent callback is wired into this gateway yet: fail closed.
            if route_mode == "cloud_only" or not self.allow_local_fallback:
                return []
            return self._not_cooled(self._local_routes(task=task, needs_vision=needs_vision))

        openrouter_model = self._task_model("OPENROUTER", task, needs_vision) or "openrouter/free"
        gemini_model = self._task_model("GEMINI", task, needs_vision)
        groq_model = self._task_model("GROQ", task, needs_vision) or os.getenv("GROQ_CHAT_MODEL", "").strip()
        cloud_model = self._task_model("CLOUD", task, needs_vision) or os.getenv("CLOUD_CHAT_MODEL", "").strip()

        candidates: dict[str, ProviderRoute | None] = {
            "openrouter": self._cloud_route(
                "openrouter", ("OPENROUTER_API_KEY",), "OPENROUTER_BASE_URL",
                "https://openrouter.ai/api/v1", ("OPENROUTER_MODEL",), openrouter_model,
            ),
            "gemini": self._cloud_route(
                "gemini", ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "GEMINI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta/openai/",
                ("GEMINI_CHAT_MODEL",), gemini_model,
            ),
            "groq": self._cloud_route(
                "groq", ("GROQ_API_KEY",), "GROQ_BASE_URL",
                "https://api.groq.com/openai/v1", ("GROQ_CHAT_MODEL",), groq_model,
            ),
            "cloud": self._cloud_route(
                "cloud", ("CLOUD_API_KEY",), "CLOUD_BASE_URL",
                "https://api.openai.com/v1", ("CLOUD_CHAT_MODEL",), cloud_model,
            ),
        }
        routes: list[ProviderRoute] = []
        for name in self.provider_order:
            route = candidates.get(name)
            if route is not None:
                routes.append(route)
        if self.provider_pref == "ollama":
            return self._not_cooled(self._local_routes(task=task, needs_vision=needs_vision))
        if self.provider_pref not in ("auto", "cloud", ""):
            # Unknown provider preference must not silently select a remote route.
            return self._not_cooled(self._local_routes(task=task, needs_vision=needs_vision))
        if route_mode != "cloud_only" and self.allow_local_fallback:
            routes.extend(self._local_routes(task=task, needs_vision=needs_vision))
        return self._not_cooled(routes)

    def _task_model(self, prefix: str, task: str, needs_vision: bool) -> str:
        lower = task.lower()
        suffixes: list[str] = []
        if needs_vision or any(word in lower for word in ("vision", "image", "screenshot")):
            suffixes.append("VISION")
        if any(word in lower for word in ("code", "coding", "program", "programming", "implement", "build", "create", "develop", "debug", "refactor", "fix bug")):
            suffixes.append("CODING")
        if any(word in lower for word in ("reason", "architect", "architecture", "plan", "brainstorm", "research", "analyze", "compare", "evaluate", "tradeoff", "think deeply")):
            suffixes.append("REASONING")
        suffixes.append("CHAT")
        for suffix in suffixes:
            value = os.getenv(f"{prefix}_{suffix}_MODEL", "").strip()
            if value:
                return value
        return os.getenv(f"{prefix}_MODEL", "").strip()

    def _local_routes(self, task: str = "", needs_vision: bool = False) -> list[ProviderRoute]:
        if OllamaClient is None:
            return []
        if self.provider_pref not in ("auto", "ollama", "cloud", ""):
            return []
        lower = task.lower()
        if needs_vision or any(word in lower for word in ("vision", "image", "screenshot")):
            model = self._first_env("OLLAMA_VISION_MODEL")
        elif any(word in lower for word in ("code", "coding", "program", "implement", "debug", "refactor")):
            model = self._first_env("OLLAMA_CODE_MODEL")
        elif any(word in lower for word in ("reason", "architect", "plan", "brainstorm", "research")):
            model = self._first_env("OLLAMA_REASONING_MODEL")
        else:
            model = self._first_env("OLLAMA_FAST_MODEL")
        model = model or self._first_env("OLLAMA_CHAT_MODEL") or "qwen2.5:7b-instruct"
        return [ProviderRoute(
            provider="ollama", model=model,
            base_url=os.getenv("OLLAMA_HOST", "http://localhost:11434").strip(),
            local=True, free=True,
        )]

    def _not_cooled(self, routes: list[ProviderRoute]) -> list[ProviderRoute]:
        now = time.monotonic()
        with self._lock:
            return [route for route in routes if self._down_until.get(route.provider, 0.0) <= now]

    def route_candidates(
        self, task: str = "", needs_vision: bool = False, route_mode: str = "default"
    ) -> list[ProviderRoute]:
        """Return eligible routes without exposing credentials."""
        return self._configured_routes(task, needs_vision, route_mode)

    def available_providers(self) -> list[str]:
        return [route.provider for route in self.route_candidates()]

    def status(self) -> dict[str, Any]:
        now = time.monotonic()
        routes = self._configured_routes()
        configured = {route.provider: route for route in routes}
        return {
            "privacy_mode": self.privacy_mode,
            "max_spend": self.max_spend or "0",
            "zero_spend_guard_active": self.zero_spend,
            "providers": [
                {
                    "provider": name,
                    "model": route.model,
                    "local": route.local,
                    "free_only": True,
                    "cooldown_seconds": max(0, round(self._down_until.get(name, 0.0) - now)),
                }
                for name, route in configured.items()
            ],
            "paid_fallback": False,
        }

    @staticmethod
    def sanitize_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Copy text messages and redact common credential patterns before cloud transmission."""
        def clean(value: Any) -> Any:
            if isinstance(value, str):
                value = _PRIVATE_KEY.sub("[REDACTED PRIVATE KEY]", value)
                value = _SECRET_ASSIGNMENT.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", value)
                for pattern in (_BEARER_TOKEN, _OPENAI_TOKEN, _GEMINI_TOKEN, _GITHUB_TOKEN):
                    value = pattern.sub("[REDACTED TOKEN]", value)
                return value
            if isinstance(value, list):
                return [clean(item) for item in value]
            if isinstance(value, dict):
                return {key: clean(item) for key, item in value.items()}
            return value

        return [clean(message) for message in messages]

    @staticmethod
    def _retry_delay(exc: Exception, status: int | None) -> float:
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", {}) or {}
        retry_after = headers.get("retry-after") or headers.get("Retry-After")
        if retry_after:
            try:
                return min(3600.0, max(1.0, float(retry_after)))
            except (TypeError, ValueError):
                try:
                    parsed = email.utils.parsedate_to_datetime(str(retry_after))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    return min(3600.0, max(1.0, (parsed - datetime.now(timezone.utc)).total_seconds()))
                except (TypeError, ValueError, OverflowError):
                    pass
        if status == 429:
            return 60.0
        if status is not None and status >= 500:
            return 20.0
        return 15.0

    def _mark_down(self, provider: str, delay: float) -> None:
        with self._lock:
            self._down_until[provider] = time.monotonic() + max(1.0, delay)

    @staticmethod
    def _ollama_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        converted: list[dict[str, Any]] = []
        for message in messages:
            content = message.get("content", "")
            if not isinstance(content, list):
                converted.append(dict(message))
                continue
            text_parts: list[str] = []
            images: list[bytes] = []
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    text_parts.append(str(part.get("text", "")))
                elif part.get("type") == "image_url":
                    image = part.get("image_url", {})
                    url = image.get("url", "") if isinstance(image, dict) else ""
                    if not isinstance(url, str) or not url.startswith("data:") or "," not in url:
                        raise GatewayUnavailable("Local vision requires an inline data-URL image.")
                    try:
                        images.append(base64.b64decode(url.split(",", 1)[1], validate=True))
                    except (ValueError, TypeError):
                        raise GatewayUnavailable("Local vision received an invalid image payload.") from None
            converted.append({
                "role": message.get("role", "user"),
                "content": "\n".join(text_parts),
                **({"images": images} if images else {}),
            })
        return converted

    def _call(self, route: ProviderRoute, messages: list[dict[str, Any]], json_mode: bool, temperature: float) -> str:
        if route.local:
            if OllamaClient is None:
                raise GatewayUnavailable("Ollama client is not installed.")
            client = OllamaClient(host=route.base_url, timeout=self.timeout)
            kwargs: dict[str, Any] = {"options": {"temperature": temperature}}
            if json_mode:
                kwargs["format"] = "json"
            response = client.chat(model=route.model, messages=self._ollama_messages(messages), **kwargs)
            return (getattr(response.message, "content", "") or "").strip()
        if OpenAI is None:
            raise GatewayUnavailable("Install the OpenAI-compatible provider client: pip install openai")
        api_key = get_secret(route.api_key_name)
        if not api_key:
            raise GatewayUnavailable("Provider credential is unavailable.")
        client = OpenAI(api_key=api_key, base_url=route.base_url, timeout=self.timeout)
        kwargs = {"temperature": temperature}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        response = client.chat.completions.create(model=route.model, messages=messages, **kwargs)
        if not response.choices:
            raise GatewayUnavailable("Provider returned an empty completion.")
        return (response.choices[0].message.content or "").strip()

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        task: str = "",
        json_mode: bool = False,
        temperature: float = 0.2,
        preferred_provider: str | None = None,
        needs_vision: bool = False,
        route_mode: str = "default",
    ) -> dict[str, Any]:
        """Complete once per eligible provider; never select a paid/unverified cloud model."""
        routes = self.route_candidates(task, needs_vision, route_mode)
        if preferred_provider:
            routes.sort(key=lambda route: 0 if route.provider == preferred_provider else 1)
        if not routes:
            if self.privacy_mode == "ask_before_cloud" and not self._env_bool("ULTRON_CLOUD_CONSENT", False):
                raise GatewayConsentRequired("Cloud use requires explicit consent; no consent UI is connected yet.")
            raise GatewayUnavailable(
                "No eligible free model is available. Check provider keys/free-model allowlist, wait for quota reset, or enable Ollama."
            )

        safe_messages = self.sanitize_messages(messages)
        errors: list[str] = []
        for route in routes:
            started = time.perf_counter()
            try:
                content = self._call(route, safe_messages, json_mode, temperature)
                elapsed_ms = (time.perf_counter() - started) * 1000
                self.last_route = {"provider": route.provider, "model": route.model, "local": str(route.local).lower()}
                return {
                    "content": content,
                    "provider": route.provider,
                    "model": route.model,
                    "local": route.local,
                    "free": True,
                    "latency_ms": round(elapsed_ms, 2),
                    "cached": False,
                }
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                if status is None:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                try:
                    status = int(status) if status is not None else None
                except (TypeError, ValueError):
                    status = None
                delay = self._retry_delay(exc, status)
                self._mark_down(route.provider, delay)
                # Do not log exception text: SDK exceptions can contain request details.
                errors.append(f"{route.provider} ({status or type(exc).__name__})")
                log.warning("Model provider %s failed; cooling down for %.0fs.", route.provider, delay)

        raise GatewayUnavailable("All eligible model providers failed: " + ", ".join(errors))
