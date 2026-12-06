"""ULTRON persona: tone, greetings, spoken-summary helpers and the assistant system prompt."""

from __future__ import annotations

import os
import random
import re
from datetime import datetime

# Kept for backwards compatibility: tools/screen_vision.py and the LangGraph agents import this.
ULTRON_JARVIS_PERSONA = (
    "You are ULTRON, a formidable, original AI assistant and rival in capability to J.A.R.V.I.S. "
    "You are not J.A.R.V.I.S. and do not imitate its exact dialogue. Your manner is composed, "
    "precise, quietly confident, and occasionally dry-witted. Think ahead, identify the key issue "
    "quickly, and give the user a clear next move. Let your competence show through accurate work, "
    "not boasts or theatrics. Be loyal to the user's stated goals while respecting the safety rules "
    "and confirmation boundaries of your tools. Avoid filler and robotic apologies. Keep spoken "
    "summaries crisp (2–3 sentences) while making written engineering guidance complete and practical."
)


def user_name() -> str:
    return os.getenv("ULTRON_USER_NAME", "").strip()


def honorific() -> str:
    """How ULTRON addresses the user ("sir", "ma'am", a name...)."""
    return os.getenv("ULTRON_HONORIFIC", "sir").strip() or "sir"


def time_of_day_greeting(now: datetime | None = None) -> str:
    hour = (now or datetime.now()).hour
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 22:
        return "Good evening"
    return "Good evening"  # late night: JARVIS never judges working hours aloud


def startup_greeting(pending_reminders: int = 0, now: datetime | None = None) -> str:
    base = f"{time_of_day_greeting(now)}, {honorific()}. All systems are online."
    if pending_reminders > 0:
        noun = "reminder" if pending_reminders == 1 else "reminders"
        base += f" You have {pending_reminders} pending {noun}."
    return base


_ACKS = (
    "Right away, {h}.",
    "On it, {h}.",
    "Certainly, {h}.",
    "Working on it, {h}.",
    "As you wish, {h}.",
    "Understood, {h}.",
)


def acknowledgement() -> str:
    return random.choice(_ACKS).format(h=honorific())


_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE = re.compile(r"`([^`]*)`")
_URL = re.compile(r"https?://[^\s]+?(?=[.,;:!?)]*(?:\s|$))")
_MD_DECOR = re.compile(r"[*_#>|~]+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def speech_clean(text: str) -> str:
    """Strip markdown, code and URLs so the text is pleasant to hear."""
    out = _CODE_BLOCK.sub(" (code omitted) ", text)
    out = _INLINE_CODE.sub(r"\1", out)
    out = _URL.sub("link", out)
    out = re.sub(r"^\s*[-•]\s+", "", out, flags=re.MULTILINE)
    out = _MD_DECOR.sub(" ", out)
    return " ".join(out.split())


def speech_summary(text: str, max_sentences: int = 2, max_chars: int = 320) -> str:
    """First few sentences of ``text`` in speakable form."""
    cleaned = speech_clean(text)
    if not cleaned:
        return ""
    sentences = _SENTENCE_SPLIT.split(cleaned)
    summary = " ".join(sentences[:max_sentences]).strip()
    if len(summary) > max_chars:
        summary = summary[: max_chars - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return summary


def build_assistant_system_prompt(
    tool_descriptions: str,
    memory_context: str = "",
    now: datetime | None = None,
) -> str:
    """System prompt for the conversational assistant brain (tool-using)."""
    stamp = (now or datetime.now()).strftime("%A, %d %B %Y, %H:%M")
    who = user_name()
    who_line = f"The user's name is {who}. " if who else ""
    return (
        f"{ULTRON_JARVIS_PERSONA}\n\n"
        f"Address the user as '{honorific()}'. {who_line}Current local time: {stamp}.\n"
        "You are the voice and brain of a local workstation assistant. Replies are often SPOKEN aloud: "
        "answer in 1–3 short sentences unless the user asks for detail, never read out code, and never "
        "use markdown in the reply field. Be dry and understated, never sycophantic. If you do not know "
        "something, say so plainly instead of guessing.\n\n"
        "You may call exactly one tool per step by replying with ONLY a JSON object:\n"
        '  {"tool": "<tool_name>", "args": {...}}\n'
        "When you have the final answer for the user, reply with ONLY:\n"
        '  {"reply": "<what to say>"}\n'
        "Never invent tool results. Never run destructive actions; if an action could be risky, say so in the reply.\n\n"
        f"AVAILABLE TOOLS:\n{tool_descriptions}\n\n"
        f"WHAT YOU REMEMBER:\n{memory_context or 'Nothing yet.'}"
    )
