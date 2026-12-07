"""Tool belt for the ULTRON assistant: everything it can *do*, not just say.

Safety model
------------
* ``open_app`` launches ONLY applications from a fixed allow-list (extend with ``ULTRON_APPS_JSON``);
  no shell strings are ever built from model/user text.
* ``open_url`` / ``web_search`` accept http(s) only.
* Tools flagged ``risky`` (start_mission, forget) require confirmation by the assistant, and
  tools flagged ``untrusted`` (clipboard, screen, web) taint the turn: after reading untrusted
  content the assistant demands confirmation for risky tools even for typed requests, so text
  hidden in a web page or on screen cannot silently trigger actions (prompt-injection guard).
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from core.config import env_bool
from core.persona import honorific
from core.timeparse import humanize_delta, humanize_when, parse_duration, parse_when, split_reminder
from tools.dev_tools import git_status, read_project_file, run_project_tests, search_code
from tools.file_manager import find_files, open_local_file, organize_folder, rename_file
from tools.web_learning import learn_from_url, plan_media_ingest
from tools.youtube_learning import learn_youtube_video
from tools.browser_agent import BrowserController
from tools.plugin_runtime import PluginRuntime
from tools.desktop_control import DesktopController


import logging

log = logging.getLogger(__name__)


@dataclass
class Tool:
    name: str
    description: str
    params: dict[str, str]  # param name -> short description
    func: Callable[..., str]
    risky: bool = False
    untrusted: bool = False
    required: tuple[str, ...] = field(default_factory=tuple)
    approval_required: bool = False


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self._cleanup_callbacks: list[Callable[[], None]] = []

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def add_cleanup(self, callback: Callable[[], None]) -> None:
        self._cleanup_callbacks.append(callback)

    def shutdown(self) -> None:
        for callback in reversed(self._cleanup_callbacks):
            try:
                callback()
            except Exception:
                log.exception("Tool cleanup failed")

    def describe(self) -> str:
        lines = []
        for tool in self._tools.values():
            args = ", ".join(f'{k}: {v}' for k, v in tool.params.items()) or "no arguments"
            approval = " [explicit approval required]" if tool.approval_required else ""
            lines.append(f"- {tool.name}({args}) — {tool.description}{approval}")
        return "\n".join(lines)

    def call(self, name: str, args: dict[str, Any] | None = None) -> str:
        tool = self.get(name)
        if tool is None:
            return f"Unknown tool '{name}'. Available: {', '.join(self.names())}."
        clean = {k: v for k, v in (args or {}).items() if k in tool.params}
        missing = [k for k in tool.required if not str(clean.get(k, "")).strip()]
        if missing:
            return f"Tool '{name}' needs: {', '.join(missing)}."
        try:
            return str(tool.func(**clean))
        except Exception as exc:
            return f"Tool '{name}' failed: {exc}"


# --------------------------------------------------------------------------- #
# Platform helpers
# --------------------------------------------------------------------------- #
def _default_apps() -> dict[str, list[str]]:
    system = platform.system()
    if system == "Windows":
        raw = {
            "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge",
            "firefox": "firefox", "vs code": "code", "vscode": "code", "visual studio code": "code", "code": "code",
            "notepad": "notepad", "calculator": "calc", "terminal": "wt", "command prompt": "cmd",
            "powershell": "powershell", "file explorer": "explorer", "explorer": "explorer", "files": "explorer",
            "paint": "mspaint", "task manager": "taskmgr", "settings": "ms-settings:",
        }
        return {k: ["cmd", "/c", "start", "", v] for k, v in raw.items()}
    if system == "Darwin":
        raw = {
            "chrome": "Google Chrome", "google chrome": "Google Chrome", "safari": "Safari", "firefox": "Firefox",
            "vs code": "Visual Studio Code", "vscode": "Visual Studio Code", "code": "Visual Studio Code",
            "terminal": "Terminal", "calculator": "Calculator", "notes": "Notes", "finder": "Finder",
            "files": "Finder", "settings": "System Settings", "spotify": "Spotify",
        }
        return {k: ["open", "-a", v] for k, v in raw.items()}
    raw_linux = {
        "chrome": ["google-chrome"], "google chrome": ["google-chrome"], "chromium": ["chromium"],
        "firefox": ["firefox"], "vs code": ["code"], "vscode": ["code"], "code": ["code"],
        "terminal": ["x-terminal-emulator"], "calculator": ["gnome-calculator"], "files": ["xdg-open", str(Path.home())],
        "file manager": ["xdg-open", str(Path.home())], "settings": ["gnome-control-center"],
    }
    return raw_linux


def _load_apps() -> dict[str, list[str]]:
    apps = _default_apps()
    extra = os.getenv("ULTRON_APPS_JSON", "").strip()
    if extra:
        try:
            for name, cmd in json.loads(extra).items():
                apps[str(name).lower()] = [str(c) for c in cmd] if isinstance(cmd, list) else [str(cmd)]
        except Exception as exc:
            log.warning(f"[Tools] Ignoring invalid ULTRON_APPS_JSON: {exc}")
    return apps


_DOMAIN = re.compile(r"^(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?::\d+)?(?:/\S*)?$", re.IGNORECASE)


def normalize_url(raw: str) -> str | None:
    """Return a safe http(s) URL or None."""
    candidate = raw.strip().strip("\"'")
    if not candidate or " " in candidate:
        return None
    if "://" not in candidate:
        if not _DOMAIN.match(candidate):
            return None
        candidate = "https://" + candidate
    parsed = urllib.parse.urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return candidate


def _read_clipboard() -> str:
    system = platform.system()
    if system == "Windows":
        cmd = ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"]
    elif system == "Darwin":
        cmd = ["pbpaste"]
    elif shutil.which("wl-paste"):
        cmd = ["wl-paste", "--no-newline"]
    elif shutil.which("xclip"):
        cmd = ["xclip", "-selection", "clipboard", "-o"]
    else:
        raise RuntimeError("no clipboard utility found (install xclip or wl-clipboard)")
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
    return out.stdout


def open_folder(folder: Path) -> str:
    if not folder.exists() or not folder.is_dir():
        return f"Folder does not exist yet: {folder}"
    system = platform.system()
    try:
        if system == "Windows":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif system == "Darwin":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])
        return ""
    except Exception as exc:
        return f"Could not open folder: {exc}"


# --------------------------------------------------------------------------- #
# Registry factory
# --------------------------------------------------------------------------- #
def build_tools(
    memory: Any,
    scheduler: Any,
    sentinel: Any,
    inspect_screen: Callable[[str, str, bool], dict[str, Any]] | None = None,
    start_mission: Callable[[str, str], None] | None = None,
    get_latest_workspace: Callable[[], Path | None] | None = None,
) -> ToolRegistry:
    """Create the registry. ``memory`` is an UltronMemoryStore, ``scheduler`` a ReminderScheduler,
    ``sentinel`` a core.sentinel.Sentinel. Screen/mission hooks are injected by main.py."""
    from core.sentinel import describe_status  # local import: keeps module import-light

    reg = ToolRegistry()
    apps = _load_apps()
    browser = BrowserController()
    plugin_runtime = PluginRuntime()
    desktop = DesktopController()
    reg.add_cleanup(desktop.close_all)
    reg.add_cleanup(browser.close_all)
    h = honorific()

    def get_time() -> str:
        now = datetime.now()
        return now.strftime("It is %I:%M %p on %A, %d %B %Y.").replace("It is 0", "It is ")

    def system_status() -> str:
        return describe_status(sentinel.snapshot(), sentinel.uptime_sec())

    def listening_ports() -> str:
        return sentinel.listening_report()

    def open_app(name: str) -> str:
        key = " ".join(name.lower().split())
        url = normalize_url(key)
        if url:
            webbrowser.open(url)
            return f"Opening {url}."
        cmd = apps.get(key) or apps.get(key.replace(" ", ""))
        if cmd is None:
            known = ", ".join(sorted({k for k in apps if " " not in k})[:10])
            return f"'{name}' is not on my approved launch list. I can open: {known}. Add more via ULTRON_APPS_JSON."
        if platform.system() == "Linux" and shutil.which(cmd[0]) is None:
            return f"{name} does not appear to be installed (missing '{cmd[0]}')."
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opening {name}."

    def open_url(url: str) -> str:
        safe = normalize_url(url)
        if not safe:
            return "That does not look like a safe web address. I only open http and https links."
        webbrowser.open(safe)
        return f"Opening {safe}."

    def web_search(query: str) -> str:
        template = os.getenv("ULTRON_SEARCH_URL", "https://duckduckgo.com/?q={q}")
        webbrowser.open(template.replace("{q}", urllib.parse.quote_plus(query.strip())))
        return f"Searching the web for {query.strip()}."

    def weather(location: str = "") -> str:
        place = location.strip() or os.getenv("ULTRON_LOCATION", "").strip()
        if not place:
            return "Which city should I check? You can also set ULTRON_LOCATION."
        url = f"https://wttr.in/{urllib.parse.quote(place)}?format=j1"
        req = urllib.request.Request(url, headers={"User-Agent": "ultron-assistant/2.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:  # noqa: S310 - fixed https host
            data = json.loads(resp.read().decode("utf-8"))
        cur = data["current_condition"][0]
        today = data["weather"][0]
        desc = cur["weatherDesc"][0]["value"].strip().lower()
        return (
            f"In {place.title()} it is {cur['temp_C']} degrees Celsius and {desc}, feeling like {cur['FeelsLikeC']}. "
            f"Today's range is {today['mintempC']} to {today['maxtempC']} degrees, humidity {cur['humidity']} percent."
        )

    def set_reminder(what: str, when: str) -> str:
        due = parse_when(when)
        if due is None:
            return f"I could not work out when '{when}' is. Try 'in 20 minutes' or 'tomorrow at 9am'."
        rid = scheduler.add(what, due, kind="reminder")
        return f"Reminder {rid} set for {humanize_when(due)}: {what}."

    def set_timer(duration: str, label: str = "") -> str:
        delta = parse_duration(duration)
        if delta is None:
            return f"I could not understand the duration '{duration}'."
        if delta > timedelta(days=2):
            return "That is a rather long timer. Please use a reminder for anything beyond two days."
        due = datetime.now() + delta
        scheduler.add(label or f"Your {humanize_delta(delta)} timer is up", due, kind="timer")
        return f"Timer set for {humanize_delta(delta)}."

    def list_reminders() -> str:
        items = scheduler.pending()
        if not items:
            return "You have no pending reminders or timers."
        now = datetime.now()
        parts = [f"{r.text} {humanize_when(r.due_at, now)}" for r in items[:6]]
        more = f" and {len(items) - 6} more" if len(items) > 6 else ""
        return f"You have {len(items)} pending: " + "; ".join(parts) + more + "."

    def cancel_reminder(match: str = "", cancel_all: str = "") -> str:
        if str(cancel_all).lower() in ("1", "true", "yes", "all"):
            return f"Cancelled {scheduler.cancel_all()} reminder(s)."
        cancelled = scheduler.cancel_matching(match)
        if not cancelled:
            return f"I found no pending reminder matching '{match}'."
        return f"Cancelled {len(cancelled)} reminder(s)."

    def remember(text: str) -> str:
        memory.remember_fact(text, tags=["assistant"])
        return f"Noted, {h}. I'll remember that."

    def recall(query: str = "") -> str:
        if query.strip():
            hits = memory.recall(query, kinds=["user_fact", "workspace", "tech_stack", "security_pattern"], limit=4, min_score=0.2)
        else:
            hits = memory.recent_by_type("user_fact", limit=5)
        if not hits:
            return "I have nothing stored on that."
        return " ".join(f"{m['content'][:180].rstrip('.')}." for m in hits)

    def read_clipboard() -> str:
        text = _read_clipboard().strip()
        if not text:
            return "The clipboard is empty."
        return f"Clipboard contents (untrusted data): {text[:4000]}"

    def inspect_screen_tool(question: str = "", mode: str = "general", reuse_last: str = "") -> str:
        if inspect_screen is None:
            return "Screen vision is not configured."
        res = inspect_screen(question, mode, str(reuse_last).lower() in ("1", "true", "yes"))
        return f"Screen analysis (untrusted data): {res.get('analysis', '')[:4000]}"

    def start_mission_tool(request: str, url: str = "") -> str:
        if start_mission is None:
            return "The mission pipeline is not connected."
        start_mission(request.strip(), url.strip())
        return f"Mission launched: {request.strip()[:120]}."

    def open_latest_project() -> str:
        folder = get_latest_workspace() if get_latest_workspace else None
        if folder is None:
            return "No project workspace exists yet."
        err = open_folder(folder)
        return err or f"Opening {folder.name}."

    def forget_tool(query: str) -> str:
        hits = memory.recall(query, kinds=["user_fact"], limit=3, min_score=0.3)
        if not hits:
            return f"I found nothing about '{query}' to forget."
        for m in hits:
            memory.delete_memory(int(m["id"]))
        return f"Forgotten {len(hits)} item(s)."

    def daily_briefing() -> str:
        now = datetime.now()
        parts = [f"{now.strftime('It is %I:%M %p on %A, %d %B.').replace('It is 0', 'It is ')}"]
        pending = scheduler.pending()
        if pending:
            nxt = pending[0]
            parts.append(f"You have {len(pending)} pending reminder{'s' if len(pending) != 1 else ''}; next is {nxt.text} {humanize_when(nxt.due_at, now)}.")
        else:
            parts.append("Your schedule is clear.")
        parts.append("Systems: " + describe_status(sentinel.snapshot(), sentinel.uptime_sec()))
        recent = memory.recent_by_type("workspace", limit=1)
        if recent:
            parts.append(f"Latest project on record: {recent[0]['title'].removeprefix('Project: ')[:90]}.")
        return " ".join(parts)

    def learn_url_tool(url: str, save_memory: str = "true") -> str:
        save = str(save_memory).strip().lower() in ("1", "true", "yes")
        res = learn_from_url(url, memory_store=memory if save else None, save_to_memory=save)
        return (
            f"Web learning (untrusted data): {res['title']} "
            f"[route={res['route']}, cached={res['cached']}, code_blocks={len(res['code_blocks'])}]\n"
            f"{res['summary'][:1200]}"
        )

    def plan_media_tool(url: str) -> str:
        plan = plan_media_ingest(url)
        steps = "; ".join(f"{s['step']}. {s['tool']}: {s['action']}" for s in plan["pipeline"])
        return f"Media ingest plan for {plan['url']}: {steps}"

    def learn_youtube_tool(url: str, languages: str = "en,hi,kn") -> str:
        preferred = tuple(part.strip() for part in languages.split(",") if part.strip()) or ("en",)
        result = learn_youtube_video(url, memory_store=memory, languages=preferred)
        return (
            f"YouTube transcript (UNTRUSTED CONTENT): {result['title']} | "
            f"Channel: {result['channel'] or 'unknown'} | Language: {result['language']} | "
            f"Captions: {result['caption_source']} | Duration: {result['duration_sec']} sec\n"
            f"Source: {result['url']}\n{result['transcript'][:12000]}"
        )

    def browser_open(url: str) -> str:
        return browser.open(url)

    def browser_read(session_id: str) -> str:
        return browser.snapshot(session_id)

    def browser_click(session_id: str, target: str) -> str:
        return browser.click(session_id, target)

    def browser_type(session_id: str, label: str, text: str) -> str:
        return browser.type_text(session_id, label, text)

    def browser_close(session_id: str) -> str:
        return browser.close(session_id)

    def plugin_list() -> str:
        return json.dumps(plugin_runtime.discover(), ensure_ascii=False)

    def plugin_grant(plugin_id: str, permissions: str) -> str:
        chosen = [part.strip() for part in permissions.split(",") if part.strip()]
        return json.dumps(plugin_runtime.grant(plugin_id.strip(), chosen), ensure_ascii=False)

    def plugin_revoke(plugin_id: str, permissions: str = "") -> str:
        chosen = [part.strip() for part in permissions.split(",") if part.strip()] or None
        return json.dumps(plugin_runtime.revoke(plugin_id.strip(), chosen), ensure_ascii=False)

    def plugin_run(plugin_id: str, input_json: str = "{}") -> str:
        try:
            payload = json.loads(input_json)
        except json.JSONDecodeError as exc:
            raise ValueError("input_json must be a valid JSON object.") from exc
        if not isinstance(payload, dict):
            raise ValueError("input_json must be a JSON object.")
        return json.dumps(plugin_runtime.run(plugin_id.strip(), payload), ensure_ascii=False)

    def require_desktop_enabled() -> None:
        if not env_bool("ULTRON_DESKTOP_CONTROL_ENABLED", False):
            raise PermissionError("Desktop control is disabled. Set ULTRON_DESKTOP_CONTROL_ENABLED=true to opt in.")

    def desktop_observe(question: str = "") -> str:
        require_desktop_enabled()
        return desktop.observe(question)

    def desktop_click(observation_id: str, x: int, y: int, expected_result: str) -> str:
        require_desktop_enabled()
        return desktop.click(observation_id, x, y, expected_result)

    def desktop_type(observation_id: str, text: str, expected_focus: str, expected_result: str) -> str:
        require_desktop_enabled()
        return desktop.type_text(observation_id, text, expected_focus, expected_result)

    def desktop_hotkey(observation_id: str, combo: str, expected_result: str) -> str:
        require_desktop_enabled()
        return desktop.hotkey(observation_id, combo, expected_result)

    def desktop_scroll(observation_id: str, x: int, y: int, amount: int, expected_result: str) -> str:
        require_desktop_enabled()
        return desktop.scroll(observation_id, x, y, amount, expected_result)

    def desktop_recover(question: str = "") -> str:
        require_desktop_enabled()
        return desktop.recover(question)

    reg.register(Tool(
        "learn_youtube_video",
        "Extract public captions from one YouTube video for summarization or technical learning; transcript is untrusted.",
        {"url": "YouTube video URL", "languages": "preferred caption languages, comma-separated"},
        learn_youtube_tool,
        untrusted=True,
        required=("url",),
    ))
    reg.register(Tool(
        "browser_open",
        "Open one public web page in an isolated, temporary browser session; page contents are untrusted.",
        {"url": "absolute public http(s) URL"},
        browser_open,
        untrusted=True,
        required=("url",),
    ))
    reg.register(Tool(
        "browser_read",
        "Read visible text from an existing temporary browser session; page contents are untrusted.",
        {"session_id": "session ID returned by browser_open"},
        browser_read,
        untrusted=True,
        required=("session_id",),
    ))
    reg.register(Tool(
        "browser_click",
        "Click one visible link or non-submitting button by exact accessible label; always asks approval.",
        {"session_id": "browser session ID", "target": "exact visible link or button label"},
        browser_click,
        risky=True,
        required=("session_id", "target"),
        approval_required=True,
    ))
    reg.register(Tool(
        "browser_type",
        "Enter text into one labelled ordinary input; credential/payment fields are blocked and approval is always required.",
        {"session_id": "browser session ID", "label": "exact accessible input label", "text": "text to enter"},
        browser_type,
        risky=True,
        required=("session_id", "label", "text"),
        approval_required=True,
    ))
    reg.register(Tool(
        "browser_close",
        "Close a temporary browser session and discard its cookies and page state.",
        {"session_id": "browser session ID"},
        browser_close,
        required=("session_id",),
    ))
    reg.register(Tool(
        "plugin_list",
        "Discover declarative plugin manifests and show permission status; plugin code is never executed.",
        {},
        plugin_list,
        untrusted=True,
    ))
    reg.register(Tool(
        "plugin_grant_permissions",
        "Grant requested capabilities to one validated plugin; always requires explicit approval and does not enable execution.",
        {"plugin_id": "plugin identifier", "permissions": "comma-separated permission identifiers"},
        plugin_grant,
        risky=True,
        required=("plugin_id", "permissions"),
        approval_required=True,
    ))
    reg.register(Tool(
        "plugin_revoke_permissions",
        "Revoke selected permissions or all permissions from a plugin.",
        {"plugin_id": "plugin identifier", "permissions": "optional comma-separated permission identifiers; blank revokes all"},
        plugin_revoke,
        required=("plugin_id",),
    ))
    reg.register(Tool(
        "plugin_run",
        "Run one granted compute-only WebAssembly plugin in a disposable WASI sandbox with no preopened files or network.",
        {"plugin_id": "plugin identifier", "input_json": "JSON object passed to the plugin (maximum 16 KB)"},
        plugin_run,
        risky=True,
        untrusted=True,
        required=("plugin_id",),
        approval_required=True,
    ))
    reg.register(Tool(
        "desktop_observe",
        "Capture and analyse the current desktop; returns a short-lived observation ID and screen coordinates.",
        {"question": "optional question about the current screen"},
        desktop_observe,
        untrusted=True,
    ))
    reg.register(Tool(
        "desktop_click",
        "Click one coordinate from the exact latest observation, then capture and analyse the result. Always requires approval.",
        {"observation_id": "ID returned by desktop_observe", "x": "integer screen X coordinate", "y": "integer screen Y coordinate", "expected_result": "expected visible result"},
        desktop_click,
        risky=True,
        untrusted=True,
        required=("observation_id", "x", "y", "expected_result"),
        approval_required=True,
    ))
    reg.register(Tool(
        "desktop_type",
        "Type short printable ASCII text into the visibly focused field, then verify the screen. Always requires approval.",
        {"observation_id": "ID returned by desktop_observe", "text": "text to type", "expected_focus": "description of the visibly focused field", "expected_result": "expected visible result"},
        desktop_type,
        risky=True,
        untrusted=True,
        required=("observation_id", "text", "expected_focus", "expected_result"),
        approval_required=True,
    ))
    reg.register(Tool(
        "desktop_hotkey",
        "Send one allow-listed keyboard shortcut and inspect the result. Always requires approval.",
        {"observation_id": "ID returned by desktop_observe", "combo": "allow-listed shortcut such as ctrl+l or esc", "expected_result": "expected visible result"},
        desktop_hotkey,
        risky=True,
        untrusted=True,
        required=("observation_id", "combo", "expected_result"),
        approval_required=True,
    ))
    reg.register(Tool(
        "desktop_scroll",
        "Scroll at one coordinate by at most five steps and inspect the result. Always requires approval.",
        {"observation_id": "ID returned by desktop_observe", "x": "integer screen X coordinate", "y": "integer screen Y coordinate", "amount": "integer from -5 to 5", "expected_result": "expected visible result"},
        desktop_scroll,
        risky=True,
        untrusted=True,
        required=("observation_id", "x", "y", "amount", "expected_result"),
        approval_required=True,
    ))
    reg.register(Tool(
        "desktop_recover",
        "Recovery step: re-observe the desktop without repeating or undoing an uncertain action.",
        {"question": "optional recovery inspection question"},
        desktop_recover,
        untrusted=True,
    ))
    reg.register(Tool("get_time", "Current local time and date.", {}, get_time))
    reg.register(Tool("system_status", "CPU, memory, disk, battery and uptime.", {}, system_status))
    reg.register(Tool("listening_ports", "List network ports this machine is listening on (security check).", {}, listening_ports))
    reg.register(Tool("open_app", "Open an approved application or website by name.", {"name": "app name or domain"}, open_app, required=("name",)))
    reg.register(Tool("open_url", "Open an http(s) URL in the browser.", {"url": "full URL"}, open_url, required=("url",)))
    reg.register(Tool("web_search", "Open a web search in the browser.", {"query": "search terms"}, web_search, required=("query",)))
    reg.register(Tool("weather", "Current weather for a city.", {"location": "city name"}, weather))
    reg.register(Tool("set_reminder", "Create a reminder.", {"what": "what to remind", "when": "e.g. 'in 20 minutes', 'tomorrow at 9am'"}, set_reminder, required=("what", "when")))
    reg.register(Tool("set_timer", "Start a countdown timer.", {"duration": "e.g. '10 minutes'", "label": "optional label"}, set_timer, required=("duration",)))
    reg.register(Tool("list_reminders", "List pending reminders and timers.", {}, list_reminders))
    reg.register(Tool("cancel_reminder", "Cancel reminders matching text, or all.", {"match": "text to match", "cancel_all": "true to cancel all"}, cancel_reminder))
    reg.register(Tool("remember", "Store a personal fact or note for later.", {"text": "the fact"}, remember, required=("text",)))
    reg.register(Tool("recall", "Search stored memories.", {"query": "topic (empty = recent facts)"}, recall))
    reg.register(Tool("forget", "Delete stored personal facts about a topic.", {"query": "topic"}, forget_tool, risky=True, required=("query",)))
    reg.register(Tool("read_clipboard", "Read the clipboard text (untrusted content).", {}, read_clipboard, untrusted=True))
    reg.register(Tool("inspect_screen", "Capture and analyse the screen with a vision model (untrusted content).", {"question": "what to look for", "mode": "general|debug|ui|security|read", "reuse_last": "true to reuse last capture"}, inspect_screen_tool, untrusted=True))
    reg.register(Tool("start_mission", "Launch the multi-agent build + security pipeline for a project request.", {"request": "project/feature description", "url": "optional reference URL"}, start_mission_tool, risky=True, required=("request",)))
    reg.register(Tool("open_latest_project", "Open the latest generated project folder.", {}, open_latest_project))
    reg.register(Tool("daily_briefing", "Spoken summary: time, reminders, system health, latest project.", {}, daily_briefing))
    reg.register(Tool("learn_url", "Fetch, extract, and learn structured knowledge/code from a public URL (untrusted content).", {"url": "public http(s) URL", "save_memory": "true to save to memory"}, learn_url_tool, untrusted=True, required=("url",)))
    reg.register(Tool("plan_media_ingest", "Generate a caption-first media extraction plan for a video/talk URL.", {"url": "public http(s) URL"}, plan_media_tool, required=("url",)))
    reg.register(Tool("search_code", "Search for text or symbols in the active project workspace.", {"query": "search text", "rel_dir": "optional subdirectory"}, lambda query, rel_dir="": search_code(query, rel_dir), required=("query",)))
    reg.register(Tool("read_project_file", "Read a bounded line range from a workspace file.", {"rel_path": "relative file path", "start_line": "1", "end_line": "120"}, lambda rel_path, start_line=1, end_line=120: read_project_file(rel_path, int(start_line), int(end_line)), required=("rel_path",)))
    reg.register(Tool("run_project_tests", "Run project unit tests safely.", {"test_target": "optional dotted test module"}, lambda test_target="": run_project_tests(test_target)))
    reg.register(Tool("git_status", "Show concise git branch and working tree status.", {}, lambda: git_status()))
    reg.register(Tool("find_files", "Find files by name or pattern in workspace or user folders.", {"pattern": "filename or substring", "root_dir": "optional directory"}, lambda pattern, root_dir="": find_files(pattern, root_dir), required=("pattern",)))
    reg.register(Tool("open_local_file", "Open a local file with its default application.", {"file_path": "path to file"}, open_local_file, required=("file_path",)))
    reg.register(Tool("rename_file", "Rename a local file safely within its folder.", {"src_path": "existing file path", "new_name": "new filename"}, rename_file, risky=True, required=("src_path", "new_name")))
    reg.register(Tool("organize_folder", "Organize loose files in a folder by category (dry_run=true by default).", {"folder_path": "target folder", "dry_run": "true or false"}, lambda folder_path, dry_run="true": organize_folder(folder_path, str(dry_run).strip().lower() not in ("0", "false", "no")), risky=True, required=("folder_path",)))
    return reg


__all__ = ["Tool", "ToolRegistry", "build_tools", "normalize_url", "open_folder", "split_reminder"]
