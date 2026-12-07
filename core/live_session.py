"""Opt-in, interruptible Gemini Live voice session.

Microphone capture is supplied by ULTRON's existing listener so only one input
stream is opened. Audio is forwarded only after the user starts Live mode.
"""

from __future__ import annotations

import asyncio
import os
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from core.persona import ULTRON_JARVIS_PERSONA, honorific
from core.llm_gateway import LLMGateway
from core.secret_store import get_secret


@dataclass
class LiveTurn:
    turn_id: int
    prompt: str
    cancelled: threading.Event
    started_at: float
    response_text: str = ""
    interrupted: bool = False


class LiveVoiceSession:
    """Stream mic audio to Gemini Live and play its audio response locally."""

    def __init__(
        self,
        responder: Callable[[str, threading.Event], str] | None = None,
        on_interrupt: Callable[[], None] | None = None,
        *,
        on_text: Callable[[str, str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.api_key = get_secret("GEMINI_API_KEY") or get_secret("GOOGLE_API_KEY")
        self.model = os.getenv("GEMINI_LIVE_MODEL", "").strip()
        self.voice = os.getenv("GEMINI_LIVE_VOICE", "Kore").strip() or "Kore"
        self._on_text = on_text
        self._on_status = on_status
        self._responder = responder
        self._on_interrupt = on_interrupt
        self._audio: queue.Queue[bytes] = queue.Queue(maxsize=24)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._output: Any = None
        self._turn_seq = 0
        self._active_turn: LiveTurn | None = None
        self.history: list[dict[str, Any]] = []

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        if not self.api_key or not self.model or self.is_running:
            return False
        gateway = LLMGateway()
        if not gateway.remote_allowed():
            self._notify("Gemini Live is blocked by ULTRON privacy settings.")
            return False
        if not gateway.is_model_free("gemini", self.model):
            self._notify("Gemini Live model is not verified as free. Add gemini:MODEL_ID to ULTRON_FREE_MODEL_ALLOWLIST only after checking your account quota and terms.")
            return False
        self._stop.clear()
        self._audio = queue.Queue(maxsize=24)
        self._thread = threading.Thread(target=self._thread_main, name="ultron-gemini-live", daemon=True)
        self._thread.start()
        return True

    def push_audio(self, samples: np.ndarray) -> None:
        """Queue one 16 kHz mono float mic block without blocking PortAudio."""
        if self._stop.is_set() or not self.is_running:
            return
        pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        try:
            self._audio.put_nowait(pcm)
        except queue.Full:
            # Keep the stream near real time instead of sending stale backlog.
            try:
                self._audio.get_nowait()
                self._audio.put_nowait(pcm)
            except queue.Empty:
                pass

    def stop(self) -> None:
        self._stop.set()

    def mode(self) -> str:
        if not self.api_key or not self.model:
            return "local_interruptible"
        gateway = LLMGateway()
        return "gemini_live" if gateway.remote_allowed() and gateway.is_model_free("gemini", self.model) else "local_interruptible"

    def interrupt(self) -> bool:
        """Cancel a compatibility text turn and stop its optional audio callback."""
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
        """Keep the original injectable text-responder interface for local callers."""
        self.interrupt()
        with self._lock:
            self._turn_seq += 1
            turn = LiveTurn(self._turn_seq, prompt.strip(), threading.Event(), time.monotonic())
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

    def _notify(self, text: str) -> None:
        if self._on_status is not None:
            try:
                self._on_status(text)
            except Exception:
                pass

    def _emit_text(self, speaker: str, text: str) -> None:
        if text and self._on_text is not None:
            try:
                self._on_text(speaker, text)
            except Exception:
                pass

    def _thread_main(self) -> None:
        try:
            asyncio.run(self._run_session())
        except ImportError:
            self._notify("Live voice needs the optional google-genai package. Install with: pip install -e .[live]")
        except Exception as exc:
            # Avoid logging request payloads, API keys, or provider response bodies.
            self._notify(f"Gemini Live stopped after a {type(exc).__name__} error.")
        finally:
            self._stop.set()
            with self._lock:
                output, self._output = self._output, None
            if output is not None:
                try:
                    output.close()
                except Exception:
                    pass
            self._notify("Gemini Live is off.")

    async def _run_session(self) -> None:
        from google import genai
        from google.genai import types
        import sounddevice as sd

        client = genai.Client(api_key=self.api_key, http_options={"api_version": "v1beta"})
        config = {
            "response_modalities": ["AUDIO"],
            "system_instruction": (
                f"{ULTRON_JARVIS_PERSONA} Address the user as {honorific()}. "
                "You are in a live spoken conversation. Keep replies concise. "
                "You cannot see the screen or run desktop tools in this live voice mode."
            ),
            "speech_config": {"voice_config": {"prebuilt_voice_config": {"voice_name": self.voice}}},
            "input_audio_transcription": {},
            "output_audio_transcription": {},
        }

        output = sd.OutputStream(samplerate=24000, channels=1, dtype="int16", blocksize=0)
        output.start()
        with self._lock:
            self._output = output

        self._notify("Connecting to Gemini Live. Microphone audio will stream to Google when connected.")
        async with client.aio.live.connect(model=self.model, config=config) as session:
            async def send_audio() -> None:
                while not self._stop.is_set():
                    try:
                        chunk = await asyncio.to_thread(self._audio.get, True, 0.15)
                    except queue.Empty:
                        continue
                    await session.send_realtime_input(
                        audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
                    )

            async def receive() -> None:
                input_text = ""
                output_text = ""
                async for response in session.receive():
                    content = response.server_content
                    if content is None:
                        continue
                    if content.interrupted:
                        with self._lock:
                            active_output = self._output
                        if active_output is not None:
                            try:
                                await asyncio.to_thread(active_output.abort)
                                await asyncio.to_thread(active_output.start)
                            except Exception:
                                pass
                    if content.input_transcription and content.input_transcription.text:
                        input_text += content.input_transcription.text
                    if content.output_transcription and content.output_transcription.text:
                        output_text += content.output_transcription.text
                    if content.model_turn is not None:
                        for part in content.model_turn.parts:
                            if part.inline_data and part.inline_data.data:
                                audio = np.frombuffer(part.inline_data.data, dtype="<i2")
                                with self._lock:
                                    active_output = self._output
                                if active_output is not None and audio.size:
                                    await asyncio.to_thread(active_output.write, audio)
                    if content.turn_complete:
                        self._emit_text("user", input_text.strip())
                        self._emit_text("ultron", output_text.strip())
                        input_text = ""
                        output_text = ""
                    if self._stop.is_set():
                        break

            sender = asyncio.create_task(send_audio())
            receiver = asyncio.create_task(receive())
            stopper = asyncio.create_task(asyncio.to_thread(self._stop.wait))
            done, pending = await asyncio.wait(
                (sender, receiver, stopper), return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                if task is not stopper:
                    task.result()
            stopper.cancel()
            await asyncio.gather(stopper, return_exceptions=True)

