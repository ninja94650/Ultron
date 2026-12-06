"""ULTRON microphone front-end: double-clap trigger, voice capture and Whisper transcription.

Upgrades over v1
----------------
* ONE input stream feeds everything (clap detector, VAD recorder, optional wake-word scanner).
  v1 opened a second stream via ``sd.rec`` while the first was running, which fails on several
  audio back-ends (and recorded the clap tail).
* Smarter clap detection: absolute peak + onset-over-noise-floor + crest factor, so speech, music
  and keyboard noise trigger far less often. ULTRON's own voice raises the bar (barge-in by a
  loud double clap still works).
* Voice-activity endpointing: recording stops when you stop talking (no fixed 6 s window).
* Whisper receives a float32 array directly (no temp WAV files), with a vocabulary prompt and a
  hallucination filter for silent clips. The model is preloaded in the background.
* ``listen_once()`` (push-to-talk / mic button) and ``open_follow_up_window()`` (conversation mode,
  no clap needed for follow-ups).
* Opt-in always-on wake word ("Ultron, ..."): ``ULTRON_WAKE_WORD=true``. NOTE: while enabled, speech
  heard in the room is transcribed locally (never stored) to look for the wake word.
* ``python -m triggers.clap_listener --calibrate`` prints live levels so thresholds can be tuned.
"""

from __future__ import annotations

import os
import queue
import re
import sys
import threading
import time
from collections import deque
from typing import Callable

import numpy as np

try:
    import sounddevice as sd
except (ImportError, OSError):  # PortAudio missing
    sd = None  # type: ignore[assignment]

try:
    import whisper  # type: ignore[import-not-found]
except ImportError:
    whisper = None


def _env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, "true" if default else "false").strip().lower() in ("1", "true", "yes", "on")


# --------------------------------------------------------------------------- #
# Pure-logic helpers (hardware independent -> unit-testable)
# --------------------------------------------------------------------------- #
class ClapDetector:
    """Detects sharp transients (claps) and pairs them into a double clap."""

    def __init__(
        self,
        threshold: float = 0.28,
        min_gap: float = 0.18,
        max_gap: float = 0.75,
        onset_ratio: float = 5.0,
        min_crest: float = 4.0,
        refractory: float = 0.08,
    ) -> None:
        self.threshold = threshold
        self.min_gap = min_gap
        self.max_gap = max_gap
        self.onset_ratio = onset_ratio
        self.min_crest = min_crest
        self.refractory = refractory
        self.noise_rms = 0.01
        self._prev_rms = 0.0
        self._clap_times: list[float] = []

    def reset(self) -> None:
        self._clap_times.clear()
        self._prev_rms = 0.0

    def process(self, block: np.ndarray, now: float, threshold_scale: float = 1.0) -> bool:
        """Feed one audio block (float32, -1..1). Returns True when a double clap completes."""
        if block.size == 0:
            return False
        peak = float(np.max(np.abs(block)))
        rms = float(np.sqrt(np.mean(np.square(block, dtype=np.float64)))) + 1e-9
        prev_rms, self._prev_rms = self._prev_rms, rms

        # A clap is a sudden jump over BOTH the ambient level and the block just before it
        # (sustained speech / music fails the second test), and it is very "peaky".
        baseline = max(self.noise_rms, 0.004, prev_rms)
        is_clap = (
            peak >= self.threshold * threshold_scale
            and peak >= self.onset_ratio * baseline
            and (peak / rms) >= self.min_crest
        )

        if not is_clap:
            # Track ambient level: rise slowly, fall faster; ignore loud non-clap events.
            if rms < self.noise_rms * 4.0:
                alpha = 0.05 if rms < self.noise_rms else 0.01
                self.noise_rms += alpha * (rms - self.noise_rms)
            return False

        if self._clap_times and (now - self._clap_times[-1]) < self.refractory:
            return False

        self._clap_times.append(now)
        self._clap_times = [t for t in self._clap_times if (now - t) <= self.max_gap + 0.1]
        if len(self._clap_times) >= 2:
            gap = self._clap_times[-1] - self._clap_times[-2]
            if self.min_gap <= gap <= self.max_gap:
                self._clap_times.clear()
                return True
        return False


class UtteranceSegmenter:
    """Energy-based voice-activity detector that cuts a stream into one utterance."""

    def __init__(
        self,
        sample_rate: int = 16000,
        abs_threshold: float = 0.02,
        silence_sec: float = 1.1,
        max_sec: float = 15.0,
        start_timeout_sec: float | None = 5.0,
        preroll_sec: float = 0.3,
        min_speech_sec: float = 0.3,
    ) -> None:
        self.sample_rate = sample_rate
        self.abs_threshold = abs_threshold
        self.preroll_sec = preroll_sec
        self.min_speech_sec = min_speech_sec
        self.silence_sec = silence_sec
        self.max_sec = max_sec
        self.start_timeout_sec = start_timeout_sec
        self._floor = 0.005
        self.reset()

    def reset(
        self,
        start_timeout_sec: float | None | str = "keep",
        silence_sec: float | None = None,
        max_sec: float | None = None,
    ) -> None:
        if start_timeout_sec != "keep":
            self.start_timeout_sec = start_timeout_sec  # type: ignore[assignment]
        if silence_sec is not None:
            self.silence_sec = silence_sec
        if max_sec is not None:
            self.max_sec = max_sec
        self._state = "waiting"
        self._preroll: deque[np.ndarray] = deque()
        self._preroll_samples = 0
        self._chunks: list[np.ndarray] = []
        self._total = 0
        self._speech_sec = 0.0
        self._silence_run = 0.0
        self._waited = 0.0

    def feed(self, block: np.ndarray) -> tuple[str, np.ndarray | None] | None:
        """Returns ``("segment", audio)``, ``("noise", None)``, ``("timeout", None)`` or None."""
        if self._state == "done" or block.size == 0:
            return None
        n = int(block.size)
        dt = n / float(self.sample_rate)
        rms = float(np.sqrt(np.mean(np.square(block, dtype=np.float64))))

        if self._state == "waiting":
            self._waited += dt
            threshold = max(self.abs_threshold, self._floor * 3.0)
            if rms >= threshold:
                self._state = "speaking"
                self._chunks = list(self._preroll) + [block]
                self._total = self._preroll_samples + n
                self._speech_sec = dt
                self._silence_run = 0.0
                # Loud speech must not drag the noise floor up with it.
                self._floor += 0.002 * (min(rms, threshold) - self._floor)
                return None

            alpha = 0.05 if rms < self._floor else 0.01
            self._floor += alpha * (rms - self._floor)
            self._preroll.append(block)
            self._preroll_samples += n
            max_pre = int(self.preroll_sec * self.sample_rate)
            while self._preroll_samples > max_pre and len(self._preroll) > 1:
                self._preroll_samples -= int(self._preroll.popleft().size)

            if self.start_timeout_sec is not None and self._waited >= self.start_timeout_sec:
                self._state = "done"
                return ("timeout", None)
            return None

        # speaking
        self._chunks.append(block)
        self._total += n
        end_threshold = max(self.abs_threshold * 0.6, self._floor * 2.0)
        if rms >= end_threshold:
            self._silence_run = 0.0
            self._speech_sec += dt
        else:
            self._silence_run += dt

        if self._silence_run >= self.silence_sec or (self._total / self.sample_rate) >= self.max_sec:
            self._state = "done"
            if self._speech_sec < self.min_speech_sec:
                return ("noise", None)
            audio = np.concatenate(self._chunks)
            keep_tail = int(0.25 * self.sample_rate)
            trim = int(self._silence_run * self.sample_rate) - keep_tail
            if trim > 0 and trim < audio.size:
                audio = audio[: audio.size - trim]
            return ("segment", audio)
        return None


_HALLUCINATIONS = {
    "you", "thank you", "thanks", "thanks for watching", "thank you for watching", "bye", "bye bye",
    "okay", "ok", "uh", "um", "hmm", "so", "oh", "yeah", "the",
}


def is_whisper_hallucination(text: str, duration_sec: float) -> bool:
    norm = re.sub(r"[^a-z ]", "", text.lower()).strip()
    if not norm:
        return True
    return duration_sec < 3.0 and norm in _HALLUCINATIONS


def extract_wake_command(text: str, wake_words: tuple[str, ...]) -> str | None:
    """``None`` -> no wake word; ``""`` -> bare wake word; otherwise the command that followed it."""
    lowered = text.lower().strip()
    for word in sorted((w.strip().lower() for w in wake_words if w.strip()), key=len, reverse=True):
        match = re.match(rf"^(?:hey|hi|ok|okay|yo)?[\s,.!]*{re.escape(word)}\b[\s,.:;!?-]*(.*)$", lowered, re.DOTALL)
        if match:
            # Use the original casing for the remainder.
            remainder_start = len(lowered) - len(match.group(1))
            return text.strip()[remainder_start:].strip()
    return None


# --------------------------------------------------------------------------- #
# Listener
# --------------------------------------------------------------------------- #
class DoubleClapListener:
    def __init__(
        self,
        on_double_clap: Callable[[], None],
        on_transcript: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        is_speaking: Callable[[], bool] | None = None,
        on_listening_changed: Callable[[bool], None] | None = None,
        on_live_audio: Callable[[np.ndarray], None] | None = None,
    ) -> None:
        self.on_double_clap = on_double_clap
        self.on_transcript = on_transcript
        self.on_status = on_status
        self.is_speaking = is_speaking or (lambda: False)
        self.on_listening_changed = on_listening_changed
        self.on_live_audio = on_live_audio

        self.sample_rate = int(os.getenv("CLAP_SAMPLE_RATE", "16000"))
        self.cooldown = float(os.getenv("CLAP_COOLDOWN_SEC", "2.0"))
        self.speaking_threshold_scale = float(os.getenv("CLAP_SPEAKING_THRESHOLD_SCALE", "2.0"))
        self._device = os.getenv("CLAP_INPUT_DEVICE", "").strip() or None

        self._clap = ClapDetector(
            threshold=float(os.getenv("CLAP_THRESHOLD", "0.28")),
            min_gap=float(os.getenv("CLAP_MIN_GAP_SEC", "0.18")),
            max_gap=float(os.getenv("CLAP_MAX_GAP_SEC", "0.75")),
            onset_ratio=float(os.getenv("CLAP_ONSET_RATIO", "5.0")),
            min_crest=float(os.getenv("CLAP_MIN_CREST", "4.0")),
        )

        self.voice_enabled = _env_bool("VOICE_ENABLED", True)
        self.whisper_model_name = os.getenv("WHISPER_MODEL", "base").strip() or "base"
        self.whisper_language = os.getenv("WHISPER_LANGUAGE", "").strip() or None
        self.whisper_prompt = os.getenv(
            "WHISPER_PROMPT",
            "ULTRON, J.A.R.V.I.S., LangGraph, Ollama, FastAPI, Next.js, Supabase, Python, Docker, OWASP.",
        )
        self.preload_whisper = _env_bool("WHISPER_PRELOAD", True)

        self.start_timeout = float(os.getenv("VOICE_START_TIMEOUT_SEC", "5.0"))
        self.follow_up_sec = float(os.getenv("ULTRON_FOLLOWUP_SEC", "6.0"))
        self._vad_threshold = float(os.getenv("VOICE_VAD_THRESHOLD", "0.02"))
        self._silence_sec = float(os.getenv("VOICE_SILENCE_SEC", "1.1"))
        self._max_sec = float(os.getenv("VOICE_MAX_SEC", os.getenv("VOICE_RECORD_SEC", "15.0")))
        self._segmenter = UtteranceSegmenter(
            self.sample_rate, self._vad_threshold, self._silence_sec, self._max_sec, self.start_timeout
        )

        self.wake_enabled = _env_bool("ULTRON_WAKE_WORD", False)
        self.wake_words = tuple(
            w.strip() for w in os.getenv("ULTRON_WAKE_WORDS", "ultron,jarvis").split(",") if w.strip()
        )
        self.wake_model_name = os.getenv("WHISPER_WAKE_MODEL", "tiny").strip() or "tiny"
        self._wake_seg = UtteranceSegmenter(
            self.sample_rate, self._vad_threshold, silence_sec=0.7, max_sec=6.0, start_timeout_sec=None,
            min_speech_sec=0.4,
        )

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._worker: threading.Thread | None = None
        self._jobs: queue.Queue[tuple] = queue.Queue()
        self._mode = "idle"  # idle | recording | busy
        self._paused = False
        self._last_trigger = 0.0
        self._announce_timeout = True

        self._models: dict[str, object] = {}
        self._model_lock = threading.Lock()

    # ------------------------------------------------------------- helpers --
    def _emit_status(self, msg: str) -> None:
        if self.on_status is not None:
            try:
                self.on_status(msg)
            except Exception:
                pass

    def _emit_listening(self, active: bool) -> None:
        if self.on_listening_changed is not None:
            try:
                self.on_listening_changed(active)
            except Exception:
                pass

    def _get_whisper_model(self, name: str | None = None):
        if whisper is None:
            return None
        model_name = name or self.whisper_model_name
        with self._model_lock:
            if model_name not in self._models:
                self._emit_status(f"Loading Whisper model '{model_name}'...")
                self._models[model_name] = whisper.load_model(model_name)
                self._emit_status(f"Whisper '{model_name}' ready.")
        return self._models[model_name]

    @property
    def is_listening(self) -> bool:
        return self._mode == "recording"

    def set_paused(self, paused: bool) -> None:
        """Pause/resume all microphone processing (e.g. while in a call)."""
        self._paused = paused
        self._clap.reset()
        self._wake_seg.reset()
        self._emit_status("Microphone paused." if paused else "Microphone active.")

    def set_live_mode(self, enabled: bool) -> bool:
        """Route the existing microphone stream to an explicitly started live session."""
        if enabled:
            if self._paused or not self.voice_enabled or self._mode != "idle":
                return False
            self._segmenter.reset()
            self._mode = "live"
            return True
        if self._mode == "live":
            self._mode = "idle"
            self._segmenter.reset()
        return True

    # ----------------------------------------------------- public triggers --
    def listen_once(self, start_timeout: float | None = None, announce_timeout: bool = True) -> bool:
        """Start capturing one voice command right now (push-to-talk). False if busy/paused."""
        if self._paused or self._mode != "idle" or not self.voice_enabled or self.on_transcript is None:
            return False
        self._mode = "busy"
        self._jobs.put(("arm", start_timeout if start_timeout is not None else self.start_timeout, announce_timeout))
        return True

    def open_follow_up_window(self) -> bool:
        """Conversation mode: listen briefly for a follow-up without requiring a clap."""
        if self.follow_up_sec <= 0:
            return False
        return self.listen_once(start_timeout=self.follow_up_sec, announce_timeout=False)

    # ------------------------------------------------------ audio callback --
    def _audio_callback(self, indata, frames, time_info, status) -> None:
        if self._stop_event.is_set() or self._paused:
            return
        block = np.array(indata[:, 0] if getattr(indata, "ndim", 1) > 1 else indata, dtype=np.float32, copy=True)
        mode = self._mode

        if mode == "live":
            if self.on_live_audio is not None:
                self.on_live_audio(block)
            return

        if mode == "recording":
            event = self._segmenter.feed(block)
            if event is not None:
                self._mode = "busy"
                kind, audio = event
                self._jobs.put(("command", audio) if kind == "segment" else ("command_end", kind))
            return

        if mode != "idle":
            return

        now = time.monotonic()
        if (now - self._last_trigger) < self.cooldown:
            return

        speaking = bool(self.is_speaking())
        scale = self.speaking_threshold_scale if speaking else 1.0
        if self._clap.process(block, now, threshold_scale=scale):
            self._mode = "busy"
            self._last_trigger = now
            self._jobs.put(("clap",))
            return

        if self.wake_enabled and self.voice_enabled:
            if speaking:
                self._wake_seg.reset()
                return
            event = self._wake_seg.feed(block)
            if event is not None:
                kind, audio = event
                self._wake_seg.reset()
                if kind == "segment" and audio is not None:
                    self._mode = "busy"
                    self._jobs.put(("wake", audio))

    # -------------------------------------------------------------- worker --
    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                job = self._jobs.get(timeout=0.2)
            except queue.Empty:
                continue
            kind = job[0]
            try:
                if kind == "clap":
                    self._handle_clap()
                elif kind == "arm":
                    self._arm_recording(start_timeout=job[1], announce_timeout=job[2])
                elif kind == "command":
                    self._handle_command(job[1])
                elif kind == "command_end":
                    self._handle_command_end(job[1])
                elif kind == "wake":
                    self._handle_wake(job[1])
            except Exception as exc:  # never let the worker die
                self._emit_status(f"Voice pipeline error: {exc}")
                self._return_to_idle()

    def _return_to_idle(self) -> None:
        self._emit_listening(False)
        self._clap.reset()
        self._wake_seg.reset()
        self._last_trigger = time.monotonic()
        self._mode = "idle"

    def _wait_until_quiet(self, timeout: float = 8.0) -> None:
        """Let ULTRON finish speaking (plus a short echo tail) before opening the mic for commands."""
        deadline = time.monotonic() + timeout
        while self.is_speaking() and time.monotonic() < deadline and not self._stop_event.is_set():
            time.sleep(0.05)
        time.sleep(0.25)

    def _handle_clap(self) -> None:
        self.on_double_clap()
        if not self.voice_enabled or self.on_transcript is None:
            self._return_to_idle()
            return
        self._arm_recording(start_timeout=self.start_timeout, announce_timeout=True)

    def _arm_recording(self, start_timeout: float, announce_timeout: bool) -> None:
        if whisper is None:
            self._emit_status("Whisper not installed; type your prompt manually.")
            self._return_to_idle()
            return
        # Loading can take seconds the first time; do it before the mic opens.
        self._get_whisper_model()
        self._wait_until_quiet()
        self._announce_timeout = announce_timeout
        self._segmenter.reset(
            start_timeout_sec=start_timeout, silence_sec=self._silence_sec, max_sec=self._max_sec
        )
        self._emit_status("Listening...")
        self._emit_listening(True)
        self._mode = "recording"  # the audio callback now fills the segmenter

    def _handle_command_end(self, reason: str) -> None:
        if reason == "timeout" and self._announce_timeout:
            self._emit_status("No speech detected; type your prompt manually.")
        elif reason == "noise":
            self._emit_status("That was too short to be a command.")
        self._return_to_idle()

    def _transcribe(self, audio: np.ndarray, model_name: str | None = None) -> str:
        model = self._get_whisper_model(model_name)
        if model is None:
            return ""
        result = model.transcribe(  # type: ignore[attr-defined]
            audio.astype(np.float32),
            fp16=False,
            language=self.whisper_language,
            initial_prompt=self.whisper_prompt,
            condition_on_previous_text=False,
            temperature=0.0,
            no_speech_threshold=0.6,
        )
        segments = result.get("segments") or []
        if segments and all(float(s.get("no_speech_prob", 0.0)) > 0.6 for s in segments):
            return ""
        text = (result.get("text") or "").strip()
        if is_whisper_hallucination(text, audio.size / float(self.sample_rate)):
            return ""
        return text

    def _handle_command(self, audio: np.ndarray) -> None:
        self._emit_listening(False)
        self._emit_status("Transcribing voice command...")
        try:
            transcript = self._transcribe(audio)
        except Exception as exc:
            self._emit_status(f"Whisper transcription error: {exc}")
            self._return_to_idle()
            return
        if transcript and self.on_transcript is not None:
            self._emit_status("Voice prompt captured.")
            # Free the mic *before* calling the handler so it may safely call listen_once() itself.
            self._return_to_idle()
            self.on_transcript(transcript)
        else:
            self._emit_status("No speech detected; enter prompt manually.")
            self._return_to_idle()

    def _handle_wake(self, audio: np.ndarray) -> None:
        try:
            text = self._transcribe(audio, self.wake_model_name)
        except Exception:
            self._return_to_idle()
            return
        command = extract_wake_command(text, self.wake_words) if text else None
        if command is None:
            self._return_to_idle()  # ordinary conversation in the room: ignore silently
            return
        if len(command.split()) >= 2 and self.on_transcript is not None:
            self.on_double_clap()  # wakes the UI / interrupts speech
            self._emit_status("Voice prompt captured.")
            self._return_to_idle()
            self.on_transcript(command)
        else:
            self._handle_clap()  # bare "Ultron" -> acknowledge and listen

    # ------------------------------------------------------------ lifecycle --
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()

        self._worker = threading.Thread(target=self._worker_loop, name="ultron-voice-worker", daemon=True)
        self._worker.start()

        if self.preload_whisper and self.voice_enabled and whisper is not None:
            threading.Thread(
                target=lambda: self._get_whisper_model(), name="ultron-whisper-preload", daemon=True
            ).start()
            if self.wake_enabled:
                threading.Thread(
                    target=lambda: self._get_whisper_model(self.wake_model_name),
                    name="ultron-whisper-wake-preload",
                    daemon=True,
                ).start()

        def _run() -> None:
            if sd is None:
                self._emit_status("Microphone unavailable (sounddevice/PortAudio missing).")
                return
            blocksize = int(self.sample_rate * 0.03)
            while not self._stop_event.is_set():
                try:
                    with sd.InputStream(
                        samplerate=self.sample_rate,
                        channels=1,
                        blocksize=blocksize,
                        dtype="float32",
                        device=self._device,
                        callback=self._audio_callback,
                    ):
                        while not self._stop_event.is_set():
                            time.sleep(0.1)
                except Exception as exc:  # unplugged / busy device: retry instead of dying silently
                    self._emit_status(f"Microphone error: {exc}. Retrying in 5 s...")
                    self._mode = "idle"
                    for _ in range(50):
                        if self._stop_event.is_set():
                            return
                        time.sleep(0.1)

        self._thread = threading.Thread(target=_run, name="ultron-clap-listener", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()


# --------------------------------------------------------------------------- #
# Calibration helper
# --------------------------------------------------------------------------- #
def calibrate(seconds: float = 12.0) -> None:
    """Print live peak / rms / crest values. Clap a few times, then speak, to choose thresholds."""
    if sd is None:
        print("sounddevice/PortAudio not available.")
        return
    sample_rate = int(os.getenv("CLAP_SAMPLE_RATE", "16000"))
    detector = ClapDetector(
        threshold=float(os.getenv("CLAP_THRESHOLD", "0.28")),
        onset_ratio=float(os.getenv("CLAP_ONSET_RATIO", "5.0")),
        min_crest=float(os.getenv("CLAP_MIN_CREST", "4.0")),
    )
    print(f"Calibrating for {seconds:.0f}s. Stay quiet 3 s, then clap twice, then speak normally.")

    def cb(indata, frames, t, status) -> None:
        block = np.array(indata[:, 0], dtype=np.float32, copy=True)
        peak = float(np.max(np.abs(block)))
        rms = float(np.sqrt(np.mean(block**2))) + 1e-9
        hit = detector.process(block, time.monotonic())
        if peak > 0.05:
            print(f"peak={peak:0.2f} rms={rms:0.3f} crest={peak / rms:0.1f} noise={detector.noise_rms:0.3f}"
                  + ("  <-- DOUBLE CLAP" if hit else ""))

    with sd.InputStream(samplerate=sample_rate, channels=1, blocksize=int(sample_rate * 0.03), callback=cb):
        time.sleep(seconds)


if __name__ == "__main__":
    if "--calibrate" in sys.argv:
        calibrate()
    else:
        print("Usage: python -m triggers.clap_listener --calibrate")

