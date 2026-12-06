"""Tiny, dependency-free natural-language time parser for reminders and timers.

Understands, e.g.:  "in 10 minutes", "in an hour and a half", "in 2 hours 15 minutes",
"at 6pm", "at 18:30", "at 7", "tomorrow at 9am", "tonight at 8", "tomorrow", "this evening".
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

_WORD_NUMBERS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "thirty": 30, "forty": 40, "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90,
}
_NUM = r"(\d+(?:\.\d+)?|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty-five|forty|fifty|sixty|ninety)"
_UNIT = r"(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)"

_DURATION_PART = re.compile(rf"\b{_NUM}\s*(?:and a half\s*)?{_UNIT}\b", re.IGNORECASE)
_HALF_HOUR = re.compile(r"\b(?:an?|one)\s+(?:hour|hr)\s+and\s+a\s+half\b", re.IGNORECASE)
_HALF_UNIT = re.compile(rf"\bhalf\s+an?\s+{_UNIT}\b", re.IGNORECASE)
_CLOCK = re.compile(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\b", re.IGNORECASE)


def _to_number(token: str) -> float:
    token = token.lower()
    if token in _WORD_NUMBERS:
        return float(_WORD_NUMBERS[token])
    return float(token)


def _unit_seconds(unit: str) -> int:
    unit = unit.lower()
    if unit.startswith("sec"):
        return 1
    if unit.startswith("min"):
        return 60
    if unit.startswith(("hour", "hr")):
        return 3600
    return 86400


def parse_duration(text: str) -> timedelta | None:
    """Parse a relative duration like "10 minutes" or "an hour and a half". None if absent."""
    lowered = text.lower()
    total = 0.0
    found = False

    if _HALF_HOUR.search(lowered):
        total += 5400
        found = True
        lowered = _HALF_HOUR.sub(" ", lowered)

    for m in _HALF_UNIT.finditer(lowered):
        total += 0.5 * _unit_seconds(m.group(1))
        found = True
    lowered = _HALF_UNIT.sub(" ", lowered)

    for m in _DURATION_PART.finditer(lowered):
        total += _to_number(m.group(1)) * _unit_seconds(m.group(2))
        found = True
        if "and a half" in m.group(0):
            total += 0.5 * _unit_seconds(m.group(2))

    return timedelta(seconds=total) if found and total > 0 else None


def parse_when(text: str, now: datetime | None = None) -> datetime | None:
    """Resolve a time expression to an absolute future datetime, or None if none was found."""
    now = (now or datetime.now()).replace(microsecond=0)
    lowered = text.lower()

    rel = re.search(r"\bin\s+(.+)", lowered)
    if rel:
        delta = parse_duration(rel.group(1))
        if delta is not None:
            return now + delta

    # "for 5 minutes" is a timer phrase, not a reminder phrase, but treat it the same.
    if re.search(r"\bfor\s+" + _NUM + r"\s*" + _UNIT, lowered):
        delta = parse_duration(lowered)
        if delta is not None:
            return now + delta

    day_offset = 0
    explicit_day = False
    if "tomorrow" in lowered:
        day_offset, explicit_day = 1, True
    elif re.search(r"\b(tonight|this evening|today)\b", lowered):
        explicit_day = True

    clock = None
    for m in _CLOCK.finditer(lowered):
        has_at = lowered[max(0, m.start() - 3): m.start() + 3].strip().startswith("at") or m.group(0).startswith("at")
        if m.group(2) or m.group(3) or has_at:
            clock = m
            break

    if clock is not None:
        hour = int(clock.group(1))
        minute = int(clock.group(2) or 0)
        meridiem = (clock.group(3) or "").replace(".", "").lower()
        if minute > 59 or hour > 24:
            return None
        if meridiem == "pm" and hour < 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        elif not meridiem and re.search(r"\b(tonight|this evening|afternoon)\b", lowered) and hour < 12:
            hour += 12
        if hour == 24:
            hour = 0
            day_offset += 1
        target = now.replace(hour=hour, minute=minute, second=0) + timedelta(days=day_offset)
        if target <= now:
            if explicit_day and day_offset == 0:
                return None  # "today at 3am" when it is already past: refuse rather than guess
            target += timedelta(days=1)
        return target

    if explicit_day:
        if "tomorrow" in lowered:
            return (now + timedelta(days=1)).replace(hour=9, minute=0, second=0)
        if re.search(r"\b(tonight|this evening)\b", lowered):
            target = now.replace(hour=20, minute=0, second=0)
            return target if target > now else None

    return None


_WHEN_TAIL = re.compile(
    r"\s*\b((?:in\s+.+?(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)(?:\s+and\s+.+?(?:minutes?|mins?))?)|"
    r"(?:(?:tomorrow|tonight|today|this evening)(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?)|"
    r"(?:at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?))\s*$",
    re.IGNORECASE,
)


def split_reminder(text: str) -> tuple[str, str]:
    """Split "remind me to call mom in 10 minutes" -> ("call mom", "in 10 minutes").

    Also handles the time-first order: "remind me in 10 minutes to call mom".
    Returns ``(what, when_text)``; ``when_text`` is empty when no time was recognised.
    """
    body = re.sub(r"^\s*(?:please\s+)?(?:remind me|set a reminder|set reminder)\s*(?:to|about|that)?\s*", "", text, flags=re.IGNORECASE).strip()
    body = body.rstrip(" .!?")

    # time-first: "in 10 minutes to call mom" / "at 6pm to take the trash out"
    lead = re.match(
        r"^((?:in\s+.+?(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?))|(?:tomorrow|tonight|today|this evening)(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?|(?:at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?))\s*(?:to|that|about)\s+(.+)$",
        body,
        re.IGNORECASE,
    )
    if lead:
        return lead.group(2).strip(), lead.group(1).strip()

    tail = _WHEN_TAIL.search(body)
    if tail:
        what = body[: tail.start()].strip().rstrip(",")
        return what, tail.group(1).strip()
    return body, ""


def humanize_delta(delta: timedelta) -> str:
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return f"{seconds} second{'s' if seconds != 1 else ''}"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours, rem = divmod(minutes, 60)
    if hours < 24:
        out = f"{hours} hour{'s' if hours != 1 else ''}"
        if rem:
            out += f" {rem} minute{'s' if rem != 1 else ''}"
        return out
    days = hours // 24
    return f"{days} day{'s' if days != 1 else ''}"


def humanize_when(when: datetime, now: datetime | None = None) -> str:
    now = now or datetime.now()
    clock = when.strftime("%I:%M %p").lstrip("0")
    if when.date() == now.date():
        return f"today at {clock}"
    if when.date() == (now + timedelta(days=1)).date():
        return f"tomorrow at {clock}"
    return when.strftime("%A %d %B at ") + clock
