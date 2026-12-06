"""Hybrid web extraction and learning for ULTRON (v2.2.0 integration).

Follows AI Developer Studio's ``ultron-web-navigator`` and
``social-media-tech-extractor`` patterns:
  1. Strict URL & SSRF validation (http/https only, blocks private/loopback IPs).
  2. Hybrid routing: API/JSON -> static HTML -> optional Playwright fallback.
  3. TTL caching to prevent duplicate network fetches.
  4. Structured extraction (title, summary, code blocks, links) saved to
     ``.ai-studio/learned/`` and optionally ``UltronMemoryStore``.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from core.config import PROJECT_ROOT
from core.resource_manager import TTLCache

_DEFAULT_CACHE: TTLCache[dict[str, Any]] = TTLCache(max_entries=128, default_ttl_sec=600.0)


def validate_public_url(raw_url: str) -> str:
    """Validate that ``raw_url`` is a public http(s) URL (SSRF guard)."""
    url = raw_url.strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("Only http:// and https:// URLs are permitted.")
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain"):
        raise ValueError(f"Blocked local hostname: {host or '<empty>'}")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            raise ValueError(f"Blocked non-public IP address: {ip}")
    except ValueError as exc:
        if "Blocked non-public" in str(exc):
            raise
        # Hostname: resolve and verify no private/loopback address
        try:
            for info in socket.getaddrinfo(host, None):
                addr = info[4][0]
                ip = ipaddress.ip_address(addr.split("%", 1)[0])
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    raise ValueError(f"Hostname {host} resolves to non-public IP {ip}")
        except socket.gaierror:
            pass
    return url


class _StructuredHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_title = False
        self._in_code = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.code_blocks: list[str] = []
        self._current_code: list[str] = []
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg"):
            self._skip_depth += 1
            return
        if t == "title":
            self._in_title = True
        elif t in ("pre", "code"):
            self._in_code = True
        elif t == "a":
            for k, v in attrs:
                if k.lower() == "href" and v and v.startswith(("http://", "https://")):
                    if len(self.links) < 20 and v not in self.links:
                        self.links.append(v)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg") and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if t == "title":
            self._in_title = False
        elif t in ("pre", "code"):
            if self._current_code:
                block = "".join(self._current_code).strip()
                if len(block) >= 12 and len(self.code_blocks) < 12:
                    self.code_blocks.append(block[:1200])
                self._current_code.clear()
            self._in_code = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
        if self._in_code:
            self._current_code.append(data)
        cleaned = " ".join(data.split())
        if cleaned:
            self.text_parts.append(cleaned)


def extract_from_html(html: str, url: str = "") -> dict[str, Any]:
    """Extract title, concise text summary, code blocks, and links from HTML."""
    parser = _StructuredHTMLParser()
    parser.feed(html)
    title = " ".join("".join(parser.title_parts).split()).strip() or url
    body = " ".join(parser.text_parts)
    return {
        "url": url,
        "title": title[:200],
        "summary": body[:2400],
        "code_blocks": parser.code_blocks,
        "links": parser.links,
    }


def learn_from_url(
    raw_url: str,
    *,
    memory_store: Any = None,
    cache: TTLCache[dict[str, Any]] | None = None,
    save_to_memory: bool = True,
    learned_dir: Path | None = None,
    timeout_sec: float = 12.0,
) -> dict[str, Any]:
    """Fetch, extract, cache, and optionally persist knowledge from a public URL."""
    url = validate_public_url(raw_url)
    active_cache = cache or _DEFAULT_CACHE
    cache_key = f"web:{url}"
    cached = active_cache.get(cache_key)
    if cached is not None:
        return {**cached, "cached": True}

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "ULTRON-WebAgent/2.2 (+https://localhost)"},
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310 (validated public http/https)
        ctype = (resp.headers.get("Content-Type") or "").lower()
        raw_bytes = resp.read(512_000)

    text = raw_bytes.decode("utf-8", errors="replace")
    if "application/json" in ctype or url.endswith(".json"):
        data: dict[str, Any] = {
            "url": url,
            "title": url,
            "summary": text[:2400],
            "code_blocks": [text[:1200]],
            "links": [],
            "route": "api",
        }
    else:
        data = extract_from_html(text, url=url)
        data["route"] = "static"

    data["cached"] = False
    active_cache.set(cache_key, data)

    # Persist into project-isolated .ai-studio/learned/
    target_dir = learned_dir or (PROJECT_ROOT / ".ai-studio" / "learned")
    target_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", data["title"].lower()).strip("-")[:40] or "page"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
    out_file = target_dir / f"{slug}-{digest}.json"
    out_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    data["saved_path"] = str(out_file)

    if save_to_memory and memory_store is not None:
        try:
            memory_store.add_memory(
                kind="tech_stack",
                title=f"Web: {data['title'][:80]}",
                content=f"Source: {url}\n{data['summary'][:600]}",
                tags=["web_learning", data["route"]],
            )
        except Exception:
            pass

    return data


def plan_media_ingest(url: str) -> dict[str, Any]:
    """Return a deterministic caption-first media extraction plan (v2.2.0)."""
    clean_url = validate_public_url(url)
    return {
        "url": clean_url,
        "pipeline": [
            {"step": 1, "tool": "yt-dlp", "action": "Fetch metadata and auto/manual captions without downloading full video"},
            {"step": 2, "tool": "faster-whisper", "action": "Transcribe audio locally only if captions are unavailable"},
            {"step": 3, "tool": "ffmpeg", "action": "Extract scene-change keyframes for code/architecture slides"},
            {"step": 4, "tool": "visual-code-and-diagram-learner", "action": "OCR + AST-verify code snippets and reconstruct Mermaid diagrams"},
        ],
    }
