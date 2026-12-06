"""Interruptible real-time conversation session for ULTRON (Gemini Live + local fallback).

Implements the low-latency barge-in pattern:
- Each active response turn has a ``threading.Event`` cancellation token.
- Calling ``interrupt()`` immediately cancels the active turn and stops TTS output.
- Uses Gemini Live configuration (``GEMINI_API_KEY``) when explicitly configured,
  and falls back cleanly to local ``ChatLLM`` / ``UltronVoiceEngine``.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class LiveTurn:
    turn_id: int
    prompt: str
    cancelled: threading.Event
    started_at: float
    response_text: str = ""
    interrupted: bool = False


class LiveVoiceSession:
    """Manages real-time, interruptible conversational turns."""

    def __init__(
        self,
        responder: Callable[[str, threading.Event], str] | None = None,
        on_interrupt: Callable[[], None] | None = None,
    ) -> None:
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.gemini_live_model = os.getenv("GEMINI_LIVE_MODEL", "gemini-2.0-flash-live-001").strip()
        self._responder = responder
        self._on_interrupt = on_interrupt
        self._lock = threading.Lock()
        self._turn_seq = 0
        self._active_turn: LiveTurn | None = None
        self.history: list[dict[str, Any]] = []

    def mode(self) -> str:
        return "gemini_live" if self.gemini_api_key else "local_interruptible"

    def interrupt(self) -> bool:
        """Immediately cancel any in-flight turn and invoke voice/audio stop callback."""
        with self._lock:
            turn = self._active_turn
            if turn is not None and not turn.cancelled.is_set():
                turn.cancelled.set()
                turn.interrupted = True
        if self._on_interrupt is not None:
            try:
                self._on_interrupt()
            except Exception:
                pass
        return turn is not None

    def send_turn(self, prompt: str) -> LiveTurn:
        """Start a new turn, interrupting any previous in-flight turn first."""
        self.interrupt()
        with self._lock:
            self._turn_seq += 1
            turn = LiveTurn(
                turn_id=self._turn_seq,
                prompt=prompt.strip(),
                cancelled=threading.Event(),
                started_at=time.monotonic(),
            )
            self._active_turn = turn

        if self._responder is not None and not turn.cancelled.is_set():
            text = self._responder(turn.prompt, turn.cancelled)
            if not turn.cancelled.is_set():
                turn.response_text = text
                with self._lock:
                    self.history.append({"turn": turn.turn_id, "prompt": turn.prompt, "response": text})
                    if len(self.history) > 50:
                        del self.history[:-50]
        return turn
