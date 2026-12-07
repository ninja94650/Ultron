"""Caption-first YouTube learning for ULTRON.

Only public YouTube video metadata/captions are fetched; video/audio files are never downloaded.
The optional yt-dlp dependency is imported lazily so the core assistant stays lightweight.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from core.config import PROJECT_ROOT

_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtube-nocookie.com"}
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
_TIMESTAMP = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?\.\d{3}\s+-->")
_TAGS = re.compile(r"<[^>]+>")


def normalize_youtube_url(raw_url: str) -> str:
    """Accept a single public YouTube video URL and return its canonical watch URL."""
    parsed = urlparse((raw_url or "").strip())
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if parsed.scheme not in ("http", "https") or host not in {"youtube.com", "m.youtube.com", "youtu.be", "youtube-nocookie.com"}:
        raise ValueError("Only public YouTube video URLs are supported.")
    if parsed.username or parsed.password or parsed.port:
        raise ValueError("Credentials and custom ports are not allowed in YouTube URLs.")

    video_id = ""
    if host == "youtu.be":
        video_id = parsed.path.strip("/").split("/", 1)[0]
    elif parsed.path == "/watch":
        video_id = parse_qs(parsed.query).get("v", [""])[0]
    else:
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
            video_id = parts[1]

    if not _VIDEO_ID.fullmatch(video_id):
        raise ValueError("The URL must identify one YouTube video (playlists are not supported).")
    return f"https://www.youtube.com/watch?v={video_id}"


def parse_vtt(text: str, max_chars: int = 40000) -> str:
    """Convert WebVTT captions into readable, de-duplicated transcript text."""
    lines: list[str] = []
    previous = ""
    for raw in text.replace("\ufeff", "").splitlines():
        line = raw.strip()
        if not line or line == "WEBVTT" or line.startswith(("NOTE", "STYLE", "REGION")):
            continue
        if _TIMESTAMP.match(line) or line.isdigit():
            continue
        line = html.unescape(_TAGS.sub("", line))
        line = " ".join(line.split())
        if not line or line == previous:
            continue
        lines.append(line)
        previous = line
        if sum(len(item) + 1 for item in lines) >= max_chars:
            break
    return "\n".join(lines)[:max_chars]


def _select_caption(
    tracks: dict[str, list[dict[str, Any]]], languages: tuple[str, ...]
) -> tuple[str, dict[str, Any]] | None:
    for language in languages:
        matches = [
            (code, entries) for code, entries in tracks.items()
            if code.lower() == language.lower() or code.lower().startswith(language.lower() + "-")
        ]
        for code, entries in matches:
            for entry in entries:
                if entry.get("ext") == "vtt" and entry.get("url"):
                    return code, entry
    for code, entries in tracks.items():
        for entry in entries:
            if entry.get("ext") == "vtt" and entry.get("url"):
                return code, entry
    return None


def learn_youtube_video(
    raw_url: str,
    *,
    memory_store: Any = None,
    learned_dir: Path | None = None,
    languages: tuple[str, ...] = ("en", "hi", "kn"),
    max_chars: int = 40000,
    downloader_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    """Extract public captions and metadata without downloading the video itself."""
    url = normalize_youtube_url(raw_url)
    if downloader_factory is None:
        try:
            from yt_dlp import YoutubeDL
        except ImportError as exc:
            raise RuntimeError("YouTube caption learning requires the optional dependency: pip install yt-dlp") from exc
        downloader_factory = YoutubeDL

    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "extract_flat": False,
        "socket_timeout": 15,
        "retries": 1,
    }
    with downloader_factory(options) as downloader:
        info = downloader.extract_info(url, download=False)
        if not isinstance(info, dict):
            raise RuntimeError("YouTube did not return video metadata.")
        tracks = info.get("subtitles") or {}
        automatic = info.get("automatic_captions") or {}
        selected = _select_caption(tracks, languages)
        caption_source = "manual"
        if selected is None:
            selected = _select_caption(automatic, languages)
            caption_source = "automatic"
        if selected is None:
            raise RuntimeError("No WebVTT captions are available for this video.")
        language, caption = selected
        response = downloader.urlopen(caption["url"])
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise RuntimeError("Caption file exceeded the 2 MB safety limit.")
        transcript = parse_vtt(raw.decode("utf-8", errors="replace"), max_chars=max_chars)

    if not transcript:
        raise RuntimeError("The selected caption track was empty.")
    video_id = str(info.get("id") or "")
    title = str(info.get("title") or video_id or "YouTube video")[:200]
    result = {
        "url": url,
        "video_id": video_id,
        "title": title,
        "channel": str(info.get("channel") or info.get("uploader") or "")[:120],
        "duration_sec": info.get("duration"),
        "language": language,
        "caption_source": caption_source,
        "transcript": transcript,
        "truncated": len(transcript) >= max_chars,
        "downloaded_video": False,
    }

    target_dir = learned_dir or (PROJECT_ROOT / ".ai-studio" / "learned")
    target_dir.mkdir(parents=True, exist_ok=True)
    out_file = target_dir / f"youtube-{video_id}.json"
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    result["saved_path"] = str(out_file)

    if memory_store is not None:
        try:
            memory_store.add_memory(
                kind="tech_stack",
                title=f"YouTube: {title[:80]}",
                content=f"Source: {url}\nTranscript excerpt (untrusted):\n{transcript[:4000]}",
                tags=["youtube_learning", "untrusted_video", language],
            )
        except Exception:
            pass
    return result
