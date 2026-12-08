from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from core.live_session import LiveVoiceSession


class LiveVoiceConsentTests(unittest.TestCase):
    def test_live_voice_does_not_start_without_explicit_consent(self) -> None:
        with patch("core.live_session.get_secret", return_value="test-key"), patch.dict(
            os.environ,
            {
                "GEMINI_LIVE_MODEL": "free-live-model",
                "ULTRON_FREE_LIVE_MODEL_ALLOWLIST": "free-live-model",
            },
            clear=True,
        ):
            session = LiveVoiceSession()
            self.assertFalse(session.start(consent_granted=False))
            self.assertFalse(session.is_running)

    def test_unallowlisted_live_model_is_rejected_even_after_consent(self) -> None:
        with patch("core.live_session.get_secret", return_value="test-key"), patch.dict(
            os.environ,
            {"GEMINI_LIVE_MODEL": "unverified-model", "ULTRON_FREE_LIVE_MODEL_ALLOWLIST": ""},
            clear=True,
        ):
            session = LiveVoiceSession()
            self.assertFalse(session.start(consent_granted=True))
            self.assertFalse(session.is_running)


if __name__ == "__main__":
    unittest.main()
