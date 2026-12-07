"""ULTRON voice output.

Upgrades over v1
----------------
* Two-stage pipeline (synthesise next sentence while the current one plays) -> no gaps.
* Sentence chunking, so barge-in ``interrupt()`` takes effect within one sentence even on
  engines that cannot be stopped mid-utterance.
* Epoch-based interruption: stale audio can never leak out after a barge-in.
* Priority queue: urgent alerts (``priority=0``) jump ahead of normal speech (``priority=1``).
* Speaking-state tracking (``is_speaking``, ``on_speaking_changed``, ``wait_until_idle``) so the
  microphone listener can ignore ULTRON's own voice and the HUD orb can animate.
* Markdown / code / URL stripping before speech.
* Cloud TTS circuit breaker (falls back to local voice for a few minutes after repeated failures).
* Local voice auto-selection (prefers a male / British voice for the J.A.R.V.I.S. feel;
  override with ``TTS_VOICE_HINT``).
"""

from __future__ import annotations

import io
import itertools
import os
import queue
import re
import threading
import time
import wave
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

try:
    import sounddevice as sd
except (ImportError, OSError):  # PortAudio missing -> speech still works via pyttsx3
    sd = None  # type: ignore[assignment]

try:
    import pyttsx3  # type: ignore[import-not-found]
except ImportError:
    pyttsx3 = None

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None  # type: ignore[assignment]

from core.persona import speech_clean

import logging

log = logging.getLogger(__name__)


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;])\s+")
_VOICE_PREFERENCES = ("david", "daniel", "george", "james", "mark", "ryan", "en-gb", "british", "male")


@dataclass(order=True)
class _Utterance:
    priority: int
    seq: int
    epoch: int = field(compare=False)
    text: str = field(compare=False)


@dataclass
class _Clip:
    epoch: int
    text: str
    audio: np.ndarray | None = None
    samplerate: int = 24000


def split_into_chunks(text: str, max_chunk_chars: int = 240) -> list[str]:
    """Split text into sentence-aligned chunks no longer than ``max_chunk_chars``."""
    chunks: list[str] = []
    current = ""
    for sentence in _SENTENCE_SPLIT.split(text.strip()):
        sentence = sentence.strip()
        if not sentence:
            continue
        while len(sentence) > max_chunk_chars:  # very long run-on sentence
            cut = sentence.rfind(" ", 0, max_chunk_chars)
            cut = cut if cut > 40 else max_chunk_chars
            chunks.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if current and len(current) + 1 + len(sentence) > max_chunk_chars:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


class UltronVoiceEngine:
    def __init__(self, on_speaking_changed: Callable[[bool], None] | None = None) -> None:
        self.enabled = os.getenv("TTS_ENABLED", "true").strip().lower() in ("1", "true", "yes")
        self.provider = os.getenv("TTS_PROVIDER", "auto").strip().lower()
        self.rate = int(os.getenv("TTS_RATE", "185"))
        self.volume = min(1.0, max(0.0, float(os.getenv("TTS_VOLUME", "1.0"))))
        self.voice_hint = os.getenv("TTS_VOICE_HINT", "").strip().lower()
        self.max_chars = int(os.getenv("TTS_MAX_CHARS", "1200"))

        self.cloud_api_key = os.getenv("CLOUD_API_KEY", "").strip()
        self.cloud_base_url = os.getenv("CLOUD_BASE_URL", "https://api.openai.com/v1").strip()
        self.cloud_tts_model = os.getenv("CLOUD_TTS_MODEL", "tts-1").strip()
        self.cloud_tts_voice = os.getenv("CLOUD_TTS_VOICE", "onyx").strip()

        self._client = (
            OpenAI(api_key=self.cloud_api_key, base_url=self.cloud_base_url, timeout=20.0)
            if (OpenAI is not None and self.cloud_api_key)
            else None
        )
        self._cloud_failures = 0
        self._cloud_disabled_until = 0.0

        self.on_speaking_changed = on_speaking_changed

        self._text_q: queue.PriorityQueue[_Utterance] = queue.PriorityQueue()
        self._clip_q: queue.Queue[_Clip] = queue.Queue(maxsize=2)
        self._seq = itertools.count()
        self._epoch = 0
        self._pending = 0
        self._state_lock = threading.RLock()
        self._idle = threading.Event()
        self._idle.set()
        self._stop_event = threading.Event()
        self._last_speech_end = 0.0
        self._local_engine: Any = None
        self._local_lock = threading.Lock()

        self._threads: list[threading.Thread] = []
        if self.enabled:
            for name, target in (("ultron-tts-synth", self._synth_loop), ("ultron-tts-play", self._play_loop)):
                t = threading.Thread(target=target, name=name, daemon=True)
                t.start()
                self._threads.append(t)

    # ------------------------------------------------------------- public --
    @property
    def is_speaking(self) -> bool:
        return self._pending > 0

    def seconds_since_speech_end(self) -> float:
        """Seconds since ULTRON last finished speaking (large if never / currently idle for long)."""
        if self.is_speaking:
            return 0.0
        return time.monotonic() - self._last_speech_end if self._last_speech_end else 1e9

    def speak(self, text: str, interrupt_current: bool = False, priority: int = 1) -> None:
        """Queue text for speech. ``priority=0`` is for urgent alerts."""
        if not self.enabled or self._stop_event.is_set():
            return
        cleaned = speech_clean(text)[: self.max_chars]
        if not cleaned:
            return
        if interrupt_current:
            self.interrupt()
        for chunk in split_into_chunks(cleaned):
            with self._state_lock:
                self._enqueue(_Utterance(priority, next(self._seq), self._epoch, chunk))

    def speak_alert(self, text: str) -> None:
        self.speak(text, priority=0)

    def interrupt(self) -> None:
        """Barge-in: stop talking immediately and discard everything queued."""
        with self._state_lock:
            self._epoch += 1
            dropped = self._drain(self._text_q) + self._drain(self._clip_q)
            for _ in range(dropped):
                self._finish_one()
        if sd is not None:
            try:
                sd.stop()
            except Exception:
                pass
        with self._local_lock:
            engine = self._local_engine
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass

    def wait_until_idle(self, timeout: float | None = None) -> bool:
        return self._idle.wait(timeout)

    def shutdown(self) -> None:
        self._stop_event.set()
        self.interrupt()

    # ----------------------------------------------------------- internals --
    def _enqueue(self, utt: _Utterance) -> None:
        was_idle = self._pending == 0
        self._pending += 1
        self._idle.clear()
        self._text_q.put(utt)
        if was_idle:
            self._notify_speaking(True)

    def _finish_one(self) -> None:
        with self._state_lock:
            if self._pending <= 0:
                return
            self._pending -= 1
            if self._pending == 0:
                self._last_speech_end = time.monotonic()
                self._idle.set()
                self._notify_speaking(False)

    def _notify_speaking(self, speaking: bool) -> None:
        cb = self.on_speaking_changed
        if cb is not None:
            try:
                cb(speaking)
            except Exception:
                pass

    @staticmethod
    def _drain(q: "queue.Queue[Any]") -> int:
        n = 0
        while True:
            try:
                q.get_nowait()
                n += 1
            except queue.Empty:
                return n

    def _use_cloud(self) -> bool:
        # Cloud TTS has no verified free-only adapter in this release. Keep speech local
        # so the zero-spend guarantee cannot be bypassed by the voice subsystem.
        return False

    def _synthesize_cloud(self, text: str) -> tuple[np.ndarray, int] | None:
        assert self._client is not None
        try:
            resp = self._client.audio.speech.create(
                model=self.cloud_tts_model,
                voice=self.cloud_tts_voice,
                input=text,
                response_format="wav",
            )
            wav_bytes = resp.read()
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                samplerate = wf.getframerate()
                channels = wf.getnchannels()
                audio = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
                if channels > 1:
                    audio = audio.reshape(-1, channels)
            if self.volume < 0.999:
                audio = (audio.astype(np.float32) * self.volume).astype(np.int16)
            self._cloud_failures = 0
            return audio, samplerate
        except Exception as exc:
            self._cloud_failures += 1
            log.warning(f"[UltronVoice] Cloud TTS failed ({exc}); using local voice.")
            if self._cloud_failures >= 3:
                self._cloud_disabled_until = time.monotonic() + 300.0
                self._cloud_failures = 0
                log.warning("[UltronVoice] Cloud TTS paused for 5 minutes after repeated failures.")
            return None

    def _synth_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                utt = self._text_q.get(timeout=0.2)
            except queue.Empty:
                continue
            if utt.epoch != self._epoch:
                self._finish_one()
                continue

            clip = _Clip(epoch=utt.epoch, text=utt.text)
            if self._use_cloud():
                result = self._synthesize_cloud(utt.text)
                if result is not None:
                    clip.audio, clip.samplerate = result

            # Hand over to the player; re-check the epoch while blocked on a full queue.
            while not self._stop_event.is_set():
                if clip.epoch != self._epoch:
                    self._finish_one()
                    break
                try:
                    self._clip_q.put(clip, timeout=0.2)
                    break
                except queue.Full:
                    continue

    def _play_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                clip = self._clip_q.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if clip.epoch == self._epoch:
                    if clip.audio is not None and sd is not None:
                        self._play_audio(clip)
                    else:
                        self._speak_local(clip)
            except Exception as exc:
                log.warning(f"[UltronVoice] Playback error: {exc}")
            finally:
                self._finish_one()

    def _play_audio(self, clip: _Clip) -> None:
        assert clip.audio is not None and sd is not None
        sd.play(clip.audio, samplerate=clip.samplerate)
        sd.wait()  # returns early when interrupt() calls sd.stop()

    def _pick_local_voice(self, engine: Any) -> None:
        try:
            voices = engine.getProperty("voices") or []
        except Exception:
            return
        wanted = (self.voice_hint,) if self.voice_hint else _VOICE_PREFERENCES
        for hint in wanted:
            for voice in voices:
                blob = f"{getattr(voice, 'name', '')} {getattr(voice, 'id', '')}".lower()
                if hint and hint in blob:
                    try:
                        engine.setProperty("voice", voice.id)
                    except Exception:
                        pass
                    return

    def _speak_local(self, clip: _Clip) -> None:
        if pyttsx3 is None:
            return
        # A fresh engine per utterance avoids the well-known pyttsx3 "runAndWait hangs after stop()" bug.
        engine = None
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", self.rate)
            engine.setProperty("volume", self.volume)
            self._pick_local_voice(engine)
            with self._local_lock:
                self._local_engine = engine
            if clip.epoch != self._epoch:
                return
            engine.say(clip.text)
            engine.runAndWait()
        except Exception as exc:
            log.warning(f"[UltronVoice] Local TTS error: {exc}")
        finally:
            with self._local_lock:
                self._local_engine = None
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    pass
