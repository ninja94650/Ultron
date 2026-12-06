"""Fast, offline intent router for ULTRON.

Clear-cut commands ("set a timer for 5 minutes", "what's on my screen", "remember that ...") are
resolved here instantly with no LLM round-trip, so they work even when Ollama is down. Anything
that does not match falls through to the tool-using language model (``core/assistant.py``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Intent:
    name: str
    args: dict[str, Any] = field(default_factory=dict)


_PREFIX = re.compile(
    r"^(?:(?:hey|hi|ok|okay|yo)[\s,]+)?(?:ultron|jarvis)?[\s,:.-]*(?:(?:please|could you|can you|would you|will you|kindly)[\s,]+)*",
    re.IGNORECASE,
)
_TRAIL = re.compile(r"[\s.!?,;:]+$")

_YES = re.compile(
    r"^(yes|yeah|yep|yup|sure|please do|go ahead|proceed|do it|confirm(ed)?|affirmative|okay|ok|absolutely|"
    r"of course|go for it|make it so|carry on|please|yes please|that'?s right|correct)\b",
    re.IGNORECASE,
)
_NO = re.compile(
    r"^(no|nope|nah|negative|cancel|don'?t|do not|abort|stop|never ?mind|not now|hold on|wait|belay that)\b",
    re.IGNORECASE,
)


def is_affirmative(text: str) -> bool:
    return bool(_YES.match(_PREFIX.sub("", text.strip(), count=1).strip()))


def is_negative(text: str) -> bool:
    return bool(_NO.match(_PREFIX.sub("", text.strip(), count=1).strip()))


_MISSION_NOUNS = (
    "app|application|website|web app|webapp|site|api|backend|back-end|frontend|front-end|dashboard|tool|bot|"
    "service|platform|saas|game|script|project|system|portal|cli|extension|plugin|library|microservice|"
    "landing page|chatbot|scraper|pipeline|server|crud|mvp|prototype|store|shop|blog|cms"
)

_SCREEN = re.compile(
    r"\b(what('?s| is) on (my |the )?screen|what am i (looking at|seeing)|look at (my |the |this )?(screen|this)|"
    r"(inspect|check|analy[sz]e|scan|read|describe|see|review) (my |the |this )?screen|"
    r"can you see (my |the |this |that )?(screen|this|that)|what do you see|"
    r"why (is|does|did|isn'?t|won'?t) (this|that|it) (fail\w*|error\w*|crash\w*|break\w*|broken|work\w*)|what('?s| is) (this|that) error|"
    r"(on|in|at) (my |the |this )?screen|"
    r"explain (this|that|the) (error|stack ?trace|exception)|what('?s| is) wrong with (this|my screen))\b",
    re.IGNORECASE,
)


def _clean(text: str) -> str:
    return _TRAIL.sub("", _PREFIX.sub("", text.strip(), count=1)).strip()


def route_intent(text: str) -> Intent | None:
    """Return the matched :class:`Intent` or ``None`` when the language model should decide."""
    raw = text.strip()
    if not raw:
        return None
    t = _clean(raw)
    low = t.lower()
    if not low:
        return Intent("greeting")

    # --- sentinel on/off (before the generic "stop") -------------------------------------------
    if re.search(r"\b(sentinel|watchdog|monitoring)\b", low):
        if re.search(r"\b(disable|turn off|stop|pause|deactivate|mute|silence)\b", low):
            return Intent("sentinel", {"enabled": False})
        if re.search(r"\b(enable|turn on|start|activate|resume|unmute)\b", low):
            return Intent("sentinel", {"enabled": True})

    # --- silence -------------------------------------------------------------------------------
    if re.fullmatch(r"(stop( talking)?|quiet|silence|shut up|be quiet|enough|that'?s enough|cancel that|hush)", low):
        return Intent("silence")

    # --- conversation reset (before "forget X") -----------------------------------------------
    if re.search(r"\b(forget|clear|reset) (our|this|the) (conversation|chat)\b|\bnew conversation\b|\bstart over\b", low):
        return Intent("reset_conversation")

    # --- memory --------------------------------------------------------------------------------
    m = re.match(r"^(?:remember|make a note|take a note|jot down|note)(?: that| down| this)?[,:]?\s+(.+)$", t, re.IGNORECASE | re.DOTALL)
    if m and not low.startswith("remember me"):
        return Intent("remember", {"text": m.group(1).strip()})

    m = re.match(r"^(?:what do you remember(?: about (.+))?|do you remember (.+)|what did i (?:tell|say to) you about (.+)|recall (.+))$", t, re.IGNORECASE)
    if m:
        topic = next((g for g in m.groups() if g), "")
        return Intent("recall", {"query": topic.strip()})

    m = re.match(r"^forget (?:that |about |what i said about )?(.+)$", t, re.IGNORECASE)
    if m:
        return Intent("forget", {"query": m.group(1).strip()})

    # --- reminders / timers --------------------------------------------------------------------
    if re.search(r"\b(cancel|delete|remove|clear)\b.*\b(reminders?|timers?|alarms?)\b", low):
        m = re.search(r"\b(?:about|for|called|named)\s+(.+)$", low)
        return Intent("cancel_reminders", {"all": "all" in low.split() or "every" in low, "needle": (m.group(1) if m else "")})

    if re.search(r"\b(list|show|what|which|any)\b.*\b(reminders?|timers?|alarms?)\b", low) or re.search(r"what'?s on my (schedule|list)", low):
        return Intent("list_reminders")

    m = re.match(r"^(?:set|start)(?: me)?(?: a| an)? (?:timer|countdown)(?: for| of)?\s*(.*)$", low) or re.match(r"^(?:timer|countdown) (?:for )?(.+)$", low)
    if m:
        return Intent("timer", {"when_text": m.group(1).strip(), "label": ""})

    if re.match(r"^(?:remind me|set (?:a )?reminder)", low):
        return Intent("reminder", {"text": t})

    m = re.match(r"^(?:wake me(?: up)?|set (?:an )?alarm)\s*(?:for |at |in )?(.+)$", low)
    if m:
        when = m.group(1).strip()
        prefix = "in " if re.match(r"^\d+\s*(?:seconds?|minutes?|mins?|hours?|hrs?)\b", when) else ""
        return Intent("reminder", {"text": f"remind me to wake up {prefix}{when}" if when.startswith(("in ", "at ", "tomorrow")) else f"remind me to wake up at {when}"})

    # --- screen vision -------------------------------------------------------------------------
    if _SCREEN.search(low):
        mode = "general"
        if re.search(r"\b(error\w*|fail\w*|crash\w*|bug\w*|exception\w*|stack ?trace|traceback|broken|wrong)\b", low):
            mode = "debug"
        elif re.search(r"\b(secret|leak|token|password|exposed|phish|suspicious|credential)\b", low):
            mode = "security"
        elif re.search(r"\b(layout|design|ux|looks? (wrong|off|bad)|accessib|contrast)\b|\bui\b", low):
            mode = "ui"
        elif re.search(r"\b(read|transcribe)\b", low):
            mode = "read"
        reuse = bool(re.search(r"\b(the (second|third|next|other|last|first) one|what about|and the|that one|previous|same screen)\b", low))
        return Intent("screen", {"question": raw, "mode": mode, "reuse_last": reuse})

    # --- system ----------------------------------------------------------------------------------
    if re.search(r"\b(daily )?briefing\b|\bbrief me\b|\bwhat'?s (on )?(my|the) (day|agenda)\b|^good (morning|evening|afternoon)\b", low):
        return Intent("briefing")
    if re.search(r"\b(system|status) (status|report|check|diagnostics?)\b|\bdiagnostics?\b|\bhow('?s| is) (the )?(system|machine|computer|pc|laptop)\b|\bhow much (cpu|ram|memory|battery|disk)\b|\b(cpu|ram|battery) (usage|status|level)\b", low):
        return Intent("status")
    if re.search(r"\b(open|listening) ports\b|\bwho'?s listening\b|\bsecurity (status|posture|check|scan)\b|\bscan (my )?(network|ports)\b|\bnetwork (status|check)\b", low):
        return Intent("ports")
    if re.search(r"\bwhat('?s| is) the time\b|\bwhat time is it\b|\bcurrent time\b|\btell me the time\b|^time$", low):
        return Intent("time")
    if re.search(r"\bwhat('?s| is) (the |today'?s )?date\b|\bwhat day is it\b|\btoday'?s date\b|\bwhat day is today\b", low):
        return Intent("date")
    if re.search(r"\b(clipboard|what i (just )?copied)\b", low):
        return Intent("clipboard", {"question": raw})

    m = re.search(r"\bweather\b(?:\s+(?:in|for|at)\s+(.+))?|\bwill it rain\b|\bis it (?:hot|cold|raining)\b", low)
    if m:
        return Intent("weather", {"location": (m.group(1) or "").strip() if m.lastindex else ""})

    # --- launching / searching -----------------------------------------------------------------
    m = re.match(r"^(?:open|launch|fire up|start up)\s+(?:up )?(?:the )?(?:my )?(.+)$", low)
    if m:
        return Intent("open", {"target": m.group(1).strip()})
    m = re.match(r"^(?:search|google|bing|duckduckgo)(?: the web| online)?(?: for)?\s+(.+)$", t, re.IGNORECASE) or re.match(r"^look up\s+(.+)$", t, re.IGNORECASE)
    if m:
        return Intent("search", {"query": m.group(1).strip()})

    # --- missions --------------------------------------------------------------------------------
    m = re.match(r"^(?:run|start|launch|begin|kick off)\s+(?:a |the |an |our )?(?:ultron )?(?:mission|pipeline|build)(?:\s+(?:for|on|to|of))?\s*(.*)$", t, re.IGNORECASE)
    if m:
        return Intent("mission", {"request": m.group(1).strip(), "url": ""})
    m = re.match(rf"^(?:build|create|make|develop|generate|design|scaffold|code|write|spin up|put together)(?: me| us)?\s+(?:a|an|the|my|our|some)\s+(.*\b(?:{_MISSION_NOUNS})\b.*)$", t, re.IGNORECASE)
    if m:
        return Intent("mission", {"request": t, "url": ""})

    # --- social / meta --------------------------------------------------------------------------
    if re.fullmatch(r"(thanks|thank you|cheers|nice work|good job|well done|great job|thanks a lot|thank you very much)( ultron| jarvis)?", low):
        return Intent("thanks")
    if re.search(r"daddy'?s home", low):
        return Intent("greeting", {"special": "home"})
    if re.fullmatch(r"(hi|hello|hey|yo|hey there|hello there|are you there|you there|wake up|good day)( ultron| jarvis)?", low):
        return Intent("greeting")
    if re.search(r"\bwhat can you do\b|\bwho are you\b|\bwhat are you\b|\bwhat are your (capabilities|abilities)\b|^help$", low):
        return Intent("capabilities")

    return None
