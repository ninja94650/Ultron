"""ULTRON screen vision: capture a monitor / region and have a multimodal model explain it.

Upgrades over v1
----------------
* Analysis modes: ``general``, ``debug`` (errors/stack traces), ``ui`` (layout/UX review),
  ``security`` (exposed secrets, phishing-looking prompts, risky settings) and ``read`` (transcribe).
* Follow-up questions reuse the last capture for a couple of minutes (``reuse_last=True``),
  so "and what about the second error?" works without re-grabbing a screen that has since changed.
* Monitor listing, region capture, configurable provider order (``VISION_PROVIDER=ollama|auto|cloud (default ollama)``).
  Set ``VISION_PROVIDER=ollama`` to guarantee screenshots never leave the machine.
* Imports of mss / ollama / openai are optional, with clear error messages instead of import crashes.
* Request timeouts, elapsed-time reporting and a short ``spoken`` summary for TTS.
"""

from __future__ import annotations

import base64
import io
import os
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image

from core.persona import ULTRON_JARVIS_PERSONA, speech_summary

try:
    import mss
except ImportError:
    mss = None  # type: ignore[assignment]

from core.llm_gateway import GatewayError, LLMGateway

import logging

log = logging.getLogger(__name__)


_MODE_INSTRUCTIONS: dict[str, str] = {
    "general": (
        "Identify any visible code, stack traces, UI layout issues, terminal errors, or architecture "
        "diagrams, and provide concrete engineering fixes."
    ),
    "debug": (
        "Focus on errors: quote the exact error text you can read, identify the most likely root cause, "
        "and give the minimal concrete fix or command to try first. Mention the file/line if visible."
    ),
    "ui": (
        "Review the visible interface like a senior product engineer: layout, hierarchy, spacing, contrast, "
        "accessibility and responsiveness problems, each with a concrete fix."
    ),
    "security": (
        "Act as a security engineer. Flag exposed secrets/tokens/keys, risky settings, suspicious or "
        "phishing-like dialogs, insecure URLs, and anything that should not be on screen. Rate each finding."
    ),
    "read": "Transcribe the important visible text faithfully, preserving structure (code blocks, tables, lists).",
}

_LAST_CAPTURE_TTL_SEC = 120.0
_last_capture: dict[str, Any] = {"png": None, "ts": 0.0}
_last_lock = threading.Lock()


def list_monitors() -> list[dict[str, int]]:
    """Return monitor geometry. Index 0 is the virtual 'all monitors' screen, 1.. are physical displays."""
    if mss is None:
        return []
    with mss.mss() as sct:
        return [dict(m) for m in sct.monitors]


def capture_monitor_png_bytes(
    monitor_index: int = 1,
    max_width: int | None = None,
    save_path: Path | None = None,
    region: tuple[int, int, int, int] | None = None,
) -> bytes:
    """Grab a monitor (or ``region=(left, top, width, height)``) as optimised PNG bytes."""
    if mss is None:
        raise RuntimeError("Screen capture requires the 'mss' package (pip install mss).")
    width_cap = max_width or int(os.getenv("VISION_MAX_WIDTH", "1600"))

    with mss.mss() as sct:
        monitors = sct.monitors
        if region is not None:
            left, top, width, height = region
            target: dict[str, int] = {"left": int(left), "top": int(top), "width": int(width), "height": int(height)}
        else:
            idx = monitor_index if 0 <= monitor_index < len(monitors) else 1
            target = monitors[idx]
        shot = sct.grab(target)
        img = Image.frombytes("RGB", shot.size, shot.rgb)

    if img.width > width_cap:
        ratio = width_cap / float(img.width)
        img = img.resize((width_cap, max(1, int(img.height * ratio))), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    png_bytes = buf.getvalue()

    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_bytes(png_bytes)

    return png_bytes


def _build_prompt(question: str, mode: str) -> str:
    instruction = _MODE_INSTRUCTIONS.get(mode, _MODE_INSTRUCTIONS["general"])
    asked = question.strip() or "Inspect what is currently visible on the user screen."
    return f"{asked}\n\n{instruction}"


def _result(provider: str, analysis: str, save_path: Path | None, started: float) -> dict[str, Any]:
    return {
        "provider": provider,
        "screenshot": str(save_path) if save_path else None,
        "analysis": analysis,
        "spoken": speech_summary(analysis, max_sentences=2, max_chars=300),
        "elapsed_sec": round(time.monotonic() - started, 2),
    }



def _analyze_with_gateway(prompt: str, png_bytes: bytes, route_mode: str) -> tuple[str, str]:
    encoded = base64.b64encode(png_bytes).decode("ascii")
    messages = [
        {"role": "system", "content": ULTRON_JARVIS_PERSONA},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}},
            ],
        },
    ]
    timeout = float(os.getenv("VISION_TIMEOUT_SEC", "90"))
    result = LLMGateway(timeout=timeout).complete(
        messages,
        task=prompt,
        temperature=0.2,
        needs_vision=True,
        route_mode=route_mode,
    )
    return (
        f"{result.get('provider', 'unknown')}:{result.get('model', 'unknown')}",
        str(result.get("content", "")),
    )


def _analyze_cloud(prompt: str, png_bytes: bytes) -> tuple[str, str]:
    """Compatibility adapter; cloud requests still pass through the free-only gateway."""
    return _analyze_with_gateway(prompt, png_bytes, "cloud_only")


def _analyze_ollama(prompt: str, png_bytes: bytes) -> tuple[str, str]:
    """Compatibility adapter; local vision still passes through the shared gateway."""
    return _analyze_with_gateway(prompt, png_bytes, "local_only")


def analyze_png_bytes(
    question: str,
    png_bytes: bytes,
    mode: str = "general",
    allow_cloud: bool | None = None,
) -> dict[str, Any]:
    """Analyse a captured PNG through the unified, free-only model gateway."""
    started = time.monotonic()
    if not png_bytes or len(png_bytes) > 20 * 1024 * 1024:
        return _result("error", "Screen vision failed: screenshot is empty or exceeds 20 MB.", None, started)

    mode = mode if mode in _MODE_INSTRUCTIONS else "general"
    prompt = _build_prompt(question, mode)
    preference = os.getenv("VISION_PROVIDER", "ollama").strip().lower()
    if allow_cloud is False or preference == "ollama":
        route_mode = "local_only"
    elif preference == "cloud":
        route_mode = "cloud_only"
    else:
        route_mode = "default"

    encoded = base64.b64encode(png_bytes).decode("ascii")
    messages = [
        {"role": "system", "content": ULTRON_JARVIS_PERSONA},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{encoded}"},
                },
            ],
        },
    ]
    try:
        timeout = float(os.getenv("VISION_TIMEOUT_SEC", "90"))
        result = LLMGateway(timeout=timeout).complete(
            messages,
            task=prompt,
            temperature=0.2,
            needs_vision=True,
            route_mode=route_mode,
        )
        analysis = str(result.get("content", "")).strip()
        if not analysis:
            raise GatewayError("The selected vision model returned an empty response.")
        provider = f"{result.get('provider', 'unknown')}:{result.get('model', 'unknown')}"
        return _result(provider, analysis, None, started)
    except GatewayError as exc:
        return _result("error", f"Screen vision failed: {exc}", None, started)
    except (TypeError, ValueError):
        return _result("error", "Screen vision failed: invalid vision timeout configuration.", None, started)


def analyze_screen(
    question: str,
    monitor_index: int = 1,
    save_path: Path | None = None,
    mode: str = "general",
    reuse_last: bool = False,
    region: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Capture or reuse a frame and try only policy-eligible gateway routes."""
    started = time.monotonic()
    mode = mode if mode in _MODE_INSTRUCTIONS else "general"

    png_bytes: bytes | None = None
    if reuse_last:
        with _last_lock:
            captured_at = float(_last_capture.get("ts", 0.0))
            if _last_capture.get("png") is not None and (time.monotonic() - captured_at) < _LAST_CAPTURE_TTL_SEC:
                png_bytes = _last_capture["png"]

    if png_bytes is None:
        try:
            png_bytes = capture_monitor_png_bytes(
                monitor_index=monitor_index,
                save_path=save_path,
                region=region,
            )
        except Exception as exc:
            return _result("error", f"Screen vision failed: could not capture the screen ({exc}).", save_path, started)
        with _last_lock:
            _last_capture["png"] = png_bytes
            _last_capture["ts"] = time.monotonic()

    prompt = _build_prompt(question, mode)
    preference = os.getenv("VISION_PROVIDER", "ollama").strip().lower()
    cloud_ready = any(
        os.getenv(key, "").strip()
        for key in ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "CLOUD_API_KEY")
    )
    if preference == "ollama":
        order = [("ollama", _analyze_ollama)]
    elif preference == "cloud":
        order = [("cloud", _analyze_cloud)]
    elif cloud_ready:
        order = [("cloud", _analyze_cloud), ("ollama", _analyze_ollama)]
    else:
        order = [("ollama", _analyze_ollama)]

    errors: list[str] = []
    for name, analyzer in order:
        try:
            provider, analysis = analyzer(prompt, png_bytes)
            if analysis.strip():
                result = _result(provider, analysis, save_path, started)
                result["elapsed_sec"] = round(time.monotonic() - started, 2)
                return result
            errors.append(f"{name}: empty response")
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            log.warning("[ScreenVision] %s gateway route failed (%s).", name, type(exc).__name__)

    return _result("error", f"Screen vision failed: {'; '.join(errors)}", save_path, started)
