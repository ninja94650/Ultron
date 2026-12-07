"""Tests for OS credential storage and environment precedence."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from core import secret_store


class _FakeKeyring:
    priority = 1

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def get_keyring(self):
        return self

    def get_password(self, service: str, name: str) -> str | None:
        return self.values.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        self.values[(service, name)] = value

    def delete_password(self, service: str, name: str) -> None:
        self.values.pop((service, name), None)


class SecretStoreTests(unittest.TestCase):
    def test_store_and_read_provider_key(self) -> None:
        backend = _FakeKeyring()
        with patch.object(secret_store, "keyring", backend), patch.dict(os.environ, {}, clear=True):
            secret_store.set_secret("OPENROUTER_API_KEY", "sample-secret")
            self.assertEqual(secret_store.get_secret("OPENROUTER_API_KEY"), "sample-secret")
            self.assertTrue(secret_store.delete_secret("OPENROUTER_API_KEY"))
            self.assertEqual(secret_store.get_secret("OPENROUTER_API_KEY"), "")

    def test_environment_value_takes_precedence(self) -> None:
        backend = _FakeKeyring()
        backend.set_password(secret_store.SERVICE_NAME, "GROQ_API_KEY", "keyring-secret")
        with patch.object(secret_store, "keyring", backend), patch.dict(
            os.environ, {"GROQ_API_KEY": "environment-secret"}, clear=True
        ):
            self.assertEqual(secret_store.get_secret("GROQ_API_KEY"), "environment-secret")

    def test_plaintext_fallback_is_not_used_for_writes(self) -> None:
        with patch.object(secret_store, "keyring", None), patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(secret_store.SecretStoreUnavailable):
                secret_store.set_secret("GEMINI_API_KEY", "secret")

    def test_unknown_credential_name_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            secret_store.set_secret("NOT_A_PROVIDER_KEY", "secret")


if __name__ == "__main__":
    unittest.main()
