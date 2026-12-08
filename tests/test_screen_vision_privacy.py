from __future__ import annotations

import unittest
from unittest.mock import patch

from tools.screen_vision import analyze_screen


class ScreenVisionConsentTests(unittest.TestCase):
    def test_screen_pixels_are_not_captured_without_explicit_consent(self) -> None:
        with patch("tools.screen_vision.capture_monitor_png_bytes") as capture:
            result = analyze_screen("read this screen", consent_granted=False)
        capture.assert_not_called()
        self.assertEqual(result["provider"], "blocked")
        self.assertIn("Explicit consent", result["analysis"])

    def test_reuse_last_does_not_bypass_consent(self) -> None:
        with patch("tools.screen_vision.capture_monitor_png_bytes") as capture:
            result = analyze_screen("follow up", reuse_last=True, consent_granted=False)
        capture.assert_not_called()
        self.assertEqual(result["provider"], "blocked")


if __name__ == "__main__":
    unittest.main()
