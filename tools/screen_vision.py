"""Consent-gated screen capture using ULTRON's free-only cloud vision gateway.

No local model backend, automatic paid model, or provider failover is available here.
The caller must obtain explicit, action-specific consent before screen pixels leave the PC.
"""

from __future__ import annotations

import base64
import io
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image

from core.llm_gateway import GatewayError, LLMGateway
from core.persona import ULTRON_JARVIS_PERSONA, speech_summary

try:
    import mss
except ImportError:
    mss = None  # type: ignore[assignment]


log = logging.getLogger(__name__)

_MODE_INSTRUCTIONS: dict[str, str] = {
    "general": "Identify visible code, stack traces, UI layout issues, terminal errors or diagrams and suggest concrete fixes.",
    "debug": "Focus on errors: quote visible error text, identify likely root cause and give the smallest safe fix.",
    "ui": "Review layout, hierarchy, spacing, contrast, accessibility and responsiveness with concrete suggestions.",
    "security": "Flag exposed secrets, tokens, risky settings, suspicious dialogs and insecure URLs. Never repeat secret values.",
    "read": "Transcribe important visible text faithfully, preserving structure.",
}

_LAST_CAPTURE_TTL_SEC = 120.0
_last_capture: dict[str, Any] = {"png": None, "ts": 0.0}
_last_lock = threading.Lock()


def list_monitors() -> list[dict[str, int]]:
    if mss is None:
        return []
    with mss.mss() as sct:
        return [dict(monitor) for monitor in sct.monitors]


def capture_monitor_png_bytes(
    monitor_index: int = 1,
    max_width: int | None = None,
    save_path: Path | None = None,
    region: tuple[int, int, int, int] | None = None,
) -> bytes:
    if mss is None:
        raise RuntimeError("Screen capture requires the mss package.")
    width_cap = max_width or int(os.getenv("VISION_MAX_WIDTH", "1600"))
    with mss.mss() as sct:
        monitors = sct.monitors
        if region is not None:
            left, top, width, height = region
            target: dict[str, int] = {
                "left": int(left), "top": int(top), "width": int(width), "height": int(height)
            }
        else:
            idx = monitor_index if 0 <= monitor_index < len(monitors) else 1
            target = monitors[idx]
        shot = sct.grab(target)
        image = Image.frombytes("RGB", shot.size, shot.rgb)
    if image.width > width_cap:
        ratio = width_cap / float(image.width)
        image = image.resize((width_cap, max(1, int(image.height * ratio))), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    png_bytes = buffer.getvalue()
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


def _analyze_cloud(prompt: str, png_bytes: bytes) -> tuple[str, str]:
    encoded = base64.b64encode(png_bytes).decode("ascii")
    gateway = LLMGateway()
    result = gateway.complete(
        [
            {"role": "system", "content": ULTRON_JARVIS_PERSONA},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}},
                ],
            },
        ],
        task=prompt,
        needs_vision=True,
        temperature=0.2,
    )
    return f"{result.get('provider')}:{result.get('model')}", str(result.get("content", ""))


def analyze_screen(
    question: str,
    monitor_index: int = 1,
    save_path: Path | None = None,
    mode: str = "general",
    reuse_last: bool = False,
    region: tuple[int, int, int, int] | None = None,
    *,
    consent_granted: bool = False,
) -> dict[str, Any]:
    """Capture and analyse only after explicit caller-provided cloud transmission consent."""
    started = time.monotonic()
    mode = mode if mode in _MODE_INSTRUCTIONS else "general"
    if not consent_granted:
        return _result(
            "blocked",
            "Screen analysis was not sent. Explicit consent for this screen capture and cloud transmission is required.",
            None,
            started,
        )

    png_bytes: bytes | None = None
    if reuse_last:
        with _last_lock:
            if _last_capture["png"] is not None and (time.monotonic() - _last_capture["ts"]) < _LAST_CAPTURE_TTL_SEC:
                png_bytes = _last_capture["png"]
    if png_bytes is None:
        try:
            png_bytes = capture_monitor_png_bytes(monitor_index=monitor_index, save_path=save_path, region=region)
        except Exception as exc:
            return _result("error", f"Screen vision failed: could not capture the screen ({type(exc).__name__}).", save_path, started)
        with _last_lock:
            _last_capture["png"] = png_bytes
            _last_capture["ts"] = time.monotonic()

    try:
        provider, analysis = _analyze_cloud(_build_prompt(question, mode), png_bytes)
        if analysis.strip():
            return _result(provider, analysis, save_path, started)
        return _result("error", "Screen vision failed: the eligible free model returned an empty response.", save_path, started)
    except GatewayError as exc:
        # Gateway errors contain no API keys or raw request payloads.
        return _result("blocked", f"Screen vision unavailable: {exc}", save_path, started)
    except Exception as exc:
        log.warning("Screen vision failed (%s).", type(exc).__name__)
        return _result("error", f"Screen vision failed ({type(exc).__name__}).", save_path, started)
