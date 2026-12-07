"""ULTRON screen vision: capture a monitor / region and have a multimodal model explain it.

Upgrades over v1
----------------
* Analysis modes: ``general``, ``debug`` (errors/stack traces), ``ui`` (layout/UX review),
  ``security`` (exposed secrets, phishing-looking prompts, risky settings) and ``read`` (transcribe).
* Follow-up questions reuse the last capture for a couple of minutes (``reuse_last=True``),
  so "and what about the second error?" works without re-grabbing a screen that has since changed.
* Monitor listing, region capture, configurable provider order (``VISION_PROVIDER=auto|cloud|ollama``).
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

try:
    from ollama import Client as OllamaClient
except ImportError:
    OllamaClient = None  # type: ignore[assignment]

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None  # type: ignore[assignment]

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


def _analyze_cloud(prompt: str, png_bytes: bytes) -> tuple[str, str]:
    cloud_key = os.getenv("CLOUD_API_KEY", "").strip()
    if OpenAI is None or not cloud_key:
        raise RuntimeError("cloud vision not configured")
    cloud_url = os.getenv("CLOUD_BASE_URL", "https://api.openai.com/v1").strip()
    model = os.getenv("CLOUD_VISION_MODEL", "gpt-4o").strip()
    b64_image = base64.b64encode(png_bytes).decode("ascii")
    client = OpenAI(api_key=cloud_key, base_url=cloud_url, timeout=float(os.getenv("VISION_TIMEOUT_SEC", "90")))
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": ULTRON_JARVIS_PERSONA},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_image}"}},
                ],
            },
        ],
        temperature=0.2,
    )
    return f"cloud:{model}", resp.choices[0].message.content or ""


def _analyze_ollama(prompt: str, png_bytes: bytes) -> tuple[str, str]:
    if OllamaClient is None:
        raise RuntimeError("the 'ollama' package is not installed")
    host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    model = os.getenv("OLLAMA_VISION_MODEL", "qwen2.5vl:7b")
    client = OllamaClient(host=host, timeout=float(os.getenv("VISION_TIMEOUT_SEC", "120")))
    resp = client.chat(
        model=model,
        messages=[
            {"role": "system", "content": ULTRON_JARVIS_PERSONA},
            {"role": "user", "content": prompt, "images": [png_bytes]},
        ],
    )
    return f"ollama:{model}", resp.message.content or ""


def analyze_png_bytes(question: str, png_bytes: bytes, mode: str = "general", allow_cloud: bool | None = None) -> dict[str, Any]:
    """Analyse an already-captured PNG so an action can be verified against that exact frame."""
    started = time.monotonic()
    if not png_bytes or len(png_bytes) > 20 * 1024 * 1024:
        return _result("error", "Screen vision failed: screenshot is empty or exceeds 20 MB.", None, started)
    mode = mode if mode in _MODE_INSTRUCTIONS else "general"
    prompt = _build_prompt(question, mode)
    pref = os.getenv("VISION_PROVIDER", "auto").strip().lower()
    cloud_ready = OpenAI is not None and bool(os.getenv("CLOUD_API_KEY", "").strip())
    if allow_cloud is False:
        order = [("ollama", _analyze_ollama)]
    elif pref == "ollama":
        order = [("ollama", _analyze_ollama)]
    elif pref == "cloud":
        order = [("cloud", _analyze_cloud)] if allow_cloud is not False else [("ollama", _analyze_ollama)]
    else:
        order = [("cloud", _analyze_cloud), ("ollama", _analyze_ollama)] if cloud_ready else [("ollama", _analyze_ollama)]

    errors: list[str] = []
    for name, fn in order:
        try:
            provider, text = fn(prompt, png_bytes)
            if text.strip():
                return _result(provider, text, None, started)
            errors.append(f"{name}: empty response")
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            log.warning("[ScreenVision] %s vision failed (%s).", name, exc)
    return _result("error", f"Screen vision failed: {'; '.join(errors)}", None, started)


def analyze_screen(
    question: str,
    monitor_index: int = 1,
    save_path: Path | None = None,
    mode: str = "general",
    reuse_last: bool = False,
    region: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Capture the screen (or reuse the last capture) and analyse it.

    Returns ``{"provider", "screenshot", "analysis", "spoken", "elapsed_sec"}``. ``analysis`` starts with
    ``"Screen vision failed"`` and ``provider`` is ``"error"`` when nothing could be analysed.
    """
    started = time.monotonic()
    mode = mode if mode in _MODE_INSTRUCTIONS else "general"

    png_bytes: bytes | None = None
    if reuse_last:
        with _last_lock:
            if _last_capture["png"] is not None and (time.monotonic() - _last_capture["ts"]) < _LAST_CAPTURE_TTL_SEC:
                png_bytes = _last_capture["png"]
    if png_bytes is None:
        try:
            png_bytes = capture_monitor_png_bytes(monitor_index=monitor_index, save_path=save_path, region=region)
        except Exception as exc:
            return _result("error", f"Screen vision failed: could not capture the screen ({exc})", save_path, started)
        with _last_lock:
            _last_capture["png"] = png_bytes
            _last_capture["ts"] = time.monotonic()

    prompt = _build_prompt(question, mode)
    pref = os.getenv("VISION_PROVIDER", "auto").strip().lower()
    cloud_ready = OpenAI is not None and bool(os.getenv("CLOUD_API_KEY", "").strip())

    if pref == "ollama":
        order = [("ollama", _analyze_ollama)]
    elif pref == "cloud":
        order = [("cloud", _analyze_cloud)]
    else:  # auto: cloud when a key is configured (v1 behaviour), local otherwise; each backs the other up
        order = [("cloud", _analyze_cloud), ("ollama", _analyze_ollama)] if cloud_ready else [("ollama", _analyze_ollama)]

    errors: list[str] = []
    for name, fn in order:
        try:
            provider, text = fn(prompt, png_bytes)
            if text.strip():
                return _result(provider, text, save_path, started)
            errors.append(f"{name}: empty response")
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            log.warning(f"[ScreenVision] {name} vision failed ({exc}).")

    return _result("error", f"Screen vision failed: {'; '.join(errors)}", save_path, started)
