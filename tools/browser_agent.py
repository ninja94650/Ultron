"""Permission-aware, ephemeral Playwright browser controller for ULTRON.

Browser pages are untrusted data. This controller never evaluates page-provided JavaScript,
downloads files, persists cookies, or submits forms. Mutating actions require an exact
assistant approval before they reach this module.
"""

from __future__ import annotations

import ipaddress
import re
import secrets
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

_SESSION_TTL_SEC = 15 * 60
_MAX_SESSIONS = 3
_MAX_PAGE_TEXT = 12000
_BLOCKED_ACTION_WORDS = re.compile(
    r"\b(pay|purchase|buy|checkout|submit|send|delete|remove|transfer|withdraw|"
    r"publish|post|confirm|sign|subscribe|unsubscribe|place order|book now)\b",
    re.IGNORECASE,
)
_SENSITIVE_FIELD_WORDS = re.compile(
    r"\b(password|passwd|passcode|otp|one.time.password|cvv|cvc|card.number|"
    r"credit.card|debit.card|bank.account|security.code)\b",
    re.IGNORECASE,
)


def _public_http_url(raw_url: str) -> str:
    """Validate a public HTTP(S) URL and reject local/private destinations."""
    parsed = urlparse((raw_url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only absolute public http(s) URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not allowed.")
    if parsed.port not in (None, 80, 443):
        raise ValueError("Non-standard ports are blocked by browser safety policy.")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal", ".test")):
        raise ValueError("Local and internal hostnames are blocked.")

    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addresses = {
                ipaddress.ip_address(item[4][0])
                for item in socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
            }
        except OSError as exc:
            raise ValueError("The destination host could not be resolved safely.") from exc

    if not addresses or any(
        not address.is_global
        or address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        for address in addresses
    ):
        raise ValueError("Private, reserved, and non-public network destinations are blocked.")
    return parsed.geturl()


@dataclass
class _BrowserSession:
    page: Any
    context: Any
    browser: Any
    touched_at: float


class BrowserController:
    """Small in-memory browser session manager; sessions are ephemeral and time-limited."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._playwright: Any = None
        self._sessions: dict[str, _BrowserSession] = {}

    def _load(self) -> None:
        if self._playwright is not None:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError(
                "Browser automation is optional. Install with: pip install -e '.[browser]' "
                "then run: playwright install chromium"
            ) from exc
        self._playwright = sync_playwright().start()

    def _route_request(self, route: Any) -> None:
        try:
            _public_http_url(route.request.url)
            route.continue_()
        except Exception:
            route.abort()

    def _expire(self) -> None:
        now = time.monotonic()
        expired = [
            session_id for session_id, session in self._sessions.items()
            if now - session.touched_at > _SESSION_TTL_SEC
        ]
        for session_id in expired:
            self.close(session_id)

    def open(self, raw_url: str) -> str:
        url = _public_http_url(raw_url)
        with self._lock:
            self._expire()
            if len(self._sessions) >= _MAX_SESSIONS:
                raise RuntimeError("Browser session limit reached. Close an existing session first.")
            self._load()
            browser = self._playwright.chromium.launch(headless=True)
            context = browser.new_context(accept_downloads=False, service_workers="block")
            page = context.new_page()
            page.set_default_timeout(8000)
            page.route("**/*", self._route_request)
            # WebSocket traffic bypasses ordinary HTTP routing; disable it entirely.
            page.route_web_socket(
                "**/*",
                lambda websocket: websocket.close(code=1008, reason="WebSockets are disabled by ULTRON policy"),
            )
            page.on("download", lambda download: download.cancel())
            page.on("popup", lambda popup: popup.close())
            session_id = secrets.token_urlsafe(18)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=20000)
                title = page.title()[:200]
                text = page.locator("body").inner_text(timeout=5000)[:_MAX_PAGE_TEXT]
            except Exception:
                context.close()
                browser.close()
                if not self._sessions and self._playwright is not None:
                    self._playwright.stop()
                    self._playwright = None
                raise
            self._sessions[session_id] = _BrowserSession(page, context, browser, time.monotonic())
            return f"Browser session: {session_id}\nTitle: {title}\nURL: {page.url}\nPage text (UNTRUSTED):\n{text}"

    def _get(self, session_id: str) -> _BrowserSession:
        self._expire()
        session = self._sessions.get(session_id)
        if session is None:
            raise ValueError("Browser session not found or expired. Open the page again.")
        session.touched_at = time.monotonic()
        return session

    def snapshot(self, session_id: str) -> str:
        with self._lock:
            session = self._get(session_id)
            text = session.page.locator("body").inner_text(timeout=5000)[:_MAX_PAGE_TEXT]
            return f"Title: {session.page.title()[:200]}\nURL: {session.page.url}\nPage text (UNTRUSTED):\n{text}"

    def click(self, session_id: str, target: str) -> str:
        label = " ".join((target or "").split())
        if not label or len(label) > 160:
            raise ValueError("Provide one visible link or button label (1–160 characters).")
        if _BLOCKED_ACTION_WORDS.search(label):
            raise ValueError("This control looks like a submission, purchase, deletion, or other high-impact action and is blocked.")
        with self._lock:
            session = self._get(session_id)
            matches = []
            for role in ("link", "button"):
                locator = session.page.get_by_role(role, name=label, exact=True)
                count = locator.count()
                if count:
                    matches.append((role, locator, count))
            if sum(item[2] for item in matches) != 1:
                raise ValueError("The target must match exactly one visible link or button.")
            role, locator, _ = matches[0]
            if not locator.is_visible():
                raise ValueError("The selected control is not visible.")
            if role == "button":
                button_type = (locator.get_attribute("type") or "submit").lower()
                if button_type != "button":
                    raise ValueError("Form-submitting buttons are blocked.")
            locator.click()
            session.touched_at = time.monotonic()
            return f"Clicked the visible {role} labelled '{label}'. Current URL: {session.page.url}"

    def type_text(self, session_id: str, label: str, text: str) -> str:
        field_label = " ".join((label or "").split())
        value = str(text)
        if not field_label or len(field_label) > 120:
            raise ValueError("Provide the exact accessible label of one input field.")
        if not value or len(value) > 2000:
            raise ValueError("Text must contain 1–2000 characters.")
        if _SENSITIVE_FIELD_WORDS.search(field_label):
            raise ValueError("Credential, one-time-code, and payment fields are blocked.")
        with self._lock:
            session = self._get(session_id)
            locator = session.page.get_by_label(field_label, exact=True)
            if locator.count() != 1 or not locator.is_visible():
                raise ValueError("The label must identify exactly one visible input.")
            input_type = (locator.get_attribute("type") or "text").lower()
            if input_type not in {"text", "search", "url", "tel", "email"}:
                raise ValueError("Only ordinary text, search, URL, telephone, and email inputs are supported.")
            name = locator.get_attribute("name") or ""
            if _SENSITIVE_FIELD_WORDS.search(name):
                raise ValueError("Credential and payment-related inputs are blocked.")
            locator.fill(value)
            session.touched_at = time.monotonic()
            return f"Entered text into the field labelled '{field_label}'. The form was not submitted."

    def close(self, session_id: str) -> str:
        with self._lock:
            session = self._sessions.pop(session_id, None)
            if session is None:
                return "Browser session is already closed."
            try:
                session.context.close()
            finally:
                session.browser.close()
            if not self._sessions and self._playwright is not None:
                self._playwright.stop()
                self._playwright = None
            return "Browser session closed; its temporary cookies and page state were discarded."

    def close_all(self) -> None:
        with self._lock:
            for session_id in list(self._sessions):
                self.close(session_id)
