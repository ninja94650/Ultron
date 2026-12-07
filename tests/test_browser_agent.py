import unittest
from unittest.mock import Mock

from tools.browser_agent import (
    _BLOCKED_ACTION_WORDS,
    _SENSITIVE_FIELD_WORDS,
    _public_http_url,
)


class BrowserSafetyTests(unittest.TestCase):
    def test_public_https_url_is_accepted(self):
        # Avoid DNS variability by testing a reserved public test domain through a mocked resolver.
        import socket
        original = socket.getaddrinfo
        socket.getaddrinfo = lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        try:
            self.assertEqual(_public_http_url("https://example.com/docs"), "https://example.com/docs")
        finally:
            socket.getaddrinfo = original

    def test_private_and_local_destinations_are_rejected(self):
        for url in (
            "http://127.0.0.1/",
            "http://192.168.1.10/",
            "http://localhost/",
            "http://printer.local/",
            "file:///etc/passwd",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _public_http_url(url)

    def test_nonstandard_ports_and_embedded_credentials_are_rejected(self):
        for url in ("https://example.com:8443/", "https://user:pass@example.com/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _public_http_url(url)

    def test_high_impact_controls_are_classified_as_blocked(self):
        for label in ("Buy now", "Submit", "Delete account", "Place order"):
            with self.subTest(label=label):
                self.assertIsNotNone(_BLOCKED_ACTION_WORDS.search(label))

    def test_credential_and_payment_fields_are_classified_as_sensitive(self):
        for label in ("Password", "One-time password", "Credit card number", "CVV"):
            with self.subTest(label=label):
                self.assertIsNotNone(_SENSITIVE_FIELD_WORDS.search(label))


if __name__ == "__main__":
    unittest.main()
