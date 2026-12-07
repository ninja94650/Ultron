"""Tests for ULTRON's free-only unified model gateway."""

from __future__ import annotations

import base64
import os
import unittest
import time
from types import SimpleNamespace
from unittest.mock import patch

from core import llm_gateway
from core.chat_llm import ChatLLM


class _FakeResponse:
    def __init__(self, text: str = "ok") -> None:
        self.choices = [SimpleNamespace(message=SimpleNamespace(content=text))]


class _RateLimited(Exception):
    status_code = 429

    def __init__(self) -> None:
        self.response = SimpleNamespace(headers={"retry-after": "17"})


class LLMGatewayTests(unittest.TestCase):
    def _env(self, **values: str):
        defaults = {
            "ASSISTANT_PROVIDER": "cloud",
            "ULTRON_PRIVACY_MODE": "cloud_free_first",
            "ULTRON_MAX_SPEND": "0",
            "ULTRON_ALLOW_LOCAL_FALLBACK": "false",
            "ULTRON_PROVIDER_ORDER": "openrouter,gemini,groq,cloud,ollama",
        }
        defaults.update(values)
        return patch.dict(os.environ, defaults, clear=True)

    def test_paid_or_unverified_model_is_rejected_before_network(self) -> None:
        with self._env(CLOUD_API_KEY="secret", CLOUD_CHAT_MODEL="paid-model", CLOUD_BASE_URL="https://example.test/v1"):
            gateway = llm_gateway.LLMGateway()
            self.assertEqual(gateway.route_candidates(), [])

    def test_openrouter_free_router_is_eligible(self) -> None:
        with self._env(OPENROUTER_API_KEY="test-key"):
            gateway = llm_gateway.LLMGateway()
            routes = gateway.route_candidates()
            self.assertEqual([(r.provider, r.model) for r in routes], [("openrouter", "openrouter/free")])

    def test_explicit_allowlist_enables_provider_model(self) -> None:
        with self._env(
            GROQ_API_KEY="test-key",
            GROQ_CHAT_MODEL="llama-free-tier",
            ULTRON_FREE_MODEL_ALLOWLIST="groq:llama-free-tier",
        ):
            gateway = llm_gateway.LLMGateway()
            self.assertEqual(gateway.available_providers(), ["groq"])

    def test_rate_limit_rotates_to_next_free_provider_and_respects_cooldown(self) -> None:
        with self._env(
            OPENROUTER_API_KEY="first-key",
            GEMINI_API_KEY="second-key",
            GEMINI_CHAT_MODEL="gemini-free-model",
            ULTRON_FREE_MODEL_ALLOWLIST="gemini:gemini-free-model",
        ):
            calls: list[str] = []

            class FakeClient:
                def __init__(self, api_key: str, **kwargs) -> None:
                    self.api_key = api_key
                    self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

                def create(self, **kwargs):
                    calls.append(self.api_key)
                    if self.api_key == "first-key":
                        raise _RateLimited()
                    return _FakeResponse("rotated")

            with patch.object(llm_gateway, "OpenAI", FakeClient):
                gateway = llm_gateway.LLMGateway()
                result = gateway.complete([{"role": "user", "content": "hello"}])
            self.assertEqual(result["provider"], "gemini")
            self.assertEqual(result["content"], "rotated")
            self.assertEqual(calls, ["first-key", "second-key"])
            remaining = gateway._down_until["openrouter"] - time.monotonic()
            self.assertGreater(remaining, 12.0)
            self.assertLessEqual(remaining, 17.0)

    def test_secrets_are_redacted_before_provider_call(self) -> None:
        with self._env(
            OPENROUTER_API_KEY="provider-key",
            ULTRON_PROVIDER_ORDER="openrouter",
        ):
            captured = {}

            class FakeClient:
                def __init__(self, **kwargs) -> None:
                    self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

                def create(self, **kwargs):
                    captured["messages"] = kwargs["messages"]
                    return _FakeResponse()

            with patch.object(llm_gateway, "OpenAI", FakeClient):
                gateway = llm_gateway.LLMGateway()
                gateway.complete([{"role": "user", "content": "api_key=do-not-send password:abc123"}])
            sent = captured["messages"][0]["content"]
            self.assertNotIn("do-not-send", sent)
            self.assertNotIn("abc123", sent)
            self.assertIn("[REDACTED]", sent)
            token_messages = llm_gateway.LLMGateway.sanitize_messages([
                {"role": "user", "content": "token sk-abcdefghijklmnopqrstuvwxyz123456"}
            ])
            self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz123456", token_messages[0]["content"])

    def test_nonzero_spend_budget_disables_all_routes(self) -> None:
        with self._env(OPENROUTER_API_KEY="test-key", ULTRON_MAX_SPEND="1"):
            self.assertEqual(llm_gateway.LLMGateway().route_candidates(), [])

    def test_local_only_blocks_cloud_routes(self) -> None:
        with self._env(
            OPENROUTER_API_KEY="test-key",
            ULTRON_PRIVACY_MODE="local_only",
            ULTRON_ALLOW_LOCAL_FALLBACK="false",
        ), patch.object(llm_gateway, "OllamaClient", object()):
            routes = llm_gateway.LLMGateway().route_candidates()
            self.assertTrue(routes)
            self.assertTrue(all(route.local for route in routes))


    def test_cloud_only_route_never_appends_local_fallback(self) -> None:
        with self._env(OPENROUTER_API_KEY="test-key", ULTRON_ALLOW_LOCAL_FALLBACK="true"):
            gateway = llm_gateway.LLMGateway()
            routes = gateway.route_candidates(route_mode="cloud_only")
            self.assertTrue(routes)
            self.assertTrue(all(not route.local for route in routes))

    def test_local_vision_payload_is_converted_to_ollama_image_bytes(self) -> None:
        image_bytes = b"small-test-image"
        encoded = base64.b64encode(image_bytes).decode("ascii")
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": "describe this"},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}},
            ],
        }]
        converted = llm_gateway.LLMGateway._ollama_messages(messages)
        self.assertEqual(converted[0]["content"], "describe this")
        self.assertEqual(converted[0]["images"], [image_bytes])

    def test_chat_llm_uses_the_shared_gateway(self) -> None:
        client = ChatLLM()
        client.gateway = SimpleNamespace(
            complete=lambda messages, **kwargs: {
                "content": "gateway response", "provider": "openrouter",
                "model": "openrouter/free", "local": False,
            }
        )
        answer = client.chat([{"role": "user", "content": "brainstorm a design"}], json_mode=False)
        self.assertEqual(answer, "gateway response")
        self.assertEqual(client.last_route["provider"], "openrouter")

    def test_ask_before_cloud_fails_closed_without_consent(self) -> None:
        with self._env(
            OPENROUTER_API_KEY="test-key",
            ULTRON_PRIVACY_MODE="ask_before_cloud",
            ULTRON_ALLOW_LOCAL_FALLBACK="false",
        ):
            gateway = llm_gateway.LLMGateway()
            self.assertEqual(gateway.route_candidates(route_mode="cloud_only"), [])


    def test_non_openrouter_free_suffix_is_not_trusted(self) -> None:
        with self._env(
            GEMINI_API_KEY="test-key",
            GEMINI_CHAT_MODEL="model:free",
            ULTRON_FREE_MODEL_ALLOWLIST="",
        ):
            self.assertEqual(llm_gateway.LLMGateway().route_candidates(), [])

    def test_provider_wildcard_does_not_authorize_unverified_models(self) -> None:
        with self._env(
            GROQ_API_KEY="test-key",
            GROQ_CHAT_MODEL="paid-model",
            ULTRON_FREE_MODEL_ALLOWLIST="groq:*",
        ):
            self.assertEqual(llm_gateway.LLMGateway().route_candidates(), [])

    def test_zero_decimal_budget_is_still_zero(self) -> None:
        with self._env(OPENROUTER_API_KEY="test-key", ULTRON_MAX_SPEND="0.00"):
            self.assertEqual(llm_gateway.LLMGateway().available_providers(), ["openrouter"])


    def test_remote_http_endpoint_is_rejected(self) -> None:
        with self._env(
            CLOUD_API_KEY="test-key",
            CLOUD_CHAT_MODEL="my-free-model",
            CLOUD_BASE_URL="http://example.com/v1",
            ULTRON_FREE_MODEL_ALLOWLIST="cloud:my-free-model",
        ):
            self.assertEqual(llm_gateway.LLMGateway().route_candidates(), [])

    def test_loopback_http_endpoint_is_allowed_when_explicitly_free(self) -> None:
        with self._env(
            CLOUD_API_KEY="test-key",
            CLOUD_CHAT_MODEL="my-free-model",
            CLOUD_BASE_URL="http://127.0.0.1:1234/v1",
            ULTRON_FREE_MODEL_ALLOWLIST="cloud:my-free-model",
            ULTRON_PROVIDER_ORDER="cloud",
        ):
            routes = llm_gateway.LLMGateway().route_candidates()
            self.assertEqual([route.provider for route in routes], ["cloud"])


    def test_route_objects_never_expose_api_key_values(self) -> None:
        with self._env(OPENROUTER_API_KEY="do-not-expose"):
            routes = llm_gateway.LLMGateway().route_candidates()
            self.assertEqual(len(routes), 1)
            self.assertFalse(hasattr(routes[0], "api_key"))
            self.assertNotIn("do-not-expose", repr(routes[0]))
            self.assertEqual(routes[0].api_key_name, "OPENROUTER_API_KEY")


if __name__ == "__main__":
    unittest.main()
