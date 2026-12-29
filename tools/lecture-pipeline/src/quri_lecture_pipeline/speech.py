"""Spoken-text normalization ported from Booth PR #65 for natural TTS synthesis."""

from __future__ import annotations

import re

_SNAKE_CASE_RE = re.compile(r"\b([a-z]+(?:_[a-z0-9]+)+)\b")
_MARKDOWN_RE = re.compile(r"[*_`]+")
_MULTI_SPACE_RE = re.compile(r"\s+")


def clean_spoken_text(text: str) -> str:
    """Normalize translated text for natural TTS delivery (remove snake_case and markdown noise)."""
    cleaned = _SNAKE_CASE_RE.sub(lambda m: m.group(1).replace("_", " "), text)
    cleaned = _MARKDOWN_RE.sub("", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    return cleaned


# Spoken form of an English dub line, for the voice only. Subtitles keep the written form.
UNITS = {
    "ms": "milliseconds",
    "GB": "gigabytes",
    "MB": "megabytes",
    "KB": "kilobytes",
    "TB": "terabytes",
    "GHz": "gigahertz",
    "fps": "frames per second",
}
_UNIT = re.compile(
    r"\b(\d+(?:\.\d+)?)\s?(" + "|".join(sorted(UNITS, key=len, reverse=True)) + r")\b"
)
_SNAKE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b")
_QUOTED_SNAKE = re.compile(
    r"""(?P<q>['"`‘’“”])(?P<id>[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+)(?P=q)"""
)
_FILE = re.compile(r"\b([A-Za-z0-9_-]+)\.(py|md|json|yaml|yml|ts|tsx|js|csv|txt|toml|sh|ipynb)\b")
_PERCENTILE = re.compile(r"\bp(50|90|95|99)\b")
_VERSION = re.compile(r"\bv(\d+(?:\.\d+)*)\b")
_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_MONTH_ALT = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE_PAREN = re.compile(
    rf"\b(?P<month>{_MONTH_ALT})\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?"
    rf",?\s*\(\s*(?P<num_month>\d{{1,2}})\s*/\s*(?P<num_day>\d{{1,2}})\s*\)",
    re.IGNORECASE,
)
_CLOCK = re.compile(r"(?<![\d:])(?P<hour>\d{1,2})[:：](?P<minute>\d{2})(?![:\d])")
_AMPM_AFTER = re.compile(r"\s*(?:[ap]\.?m\.?)\b", re.IGNORECASE)


def strip_redundant_numeric_dates(text: str) -> str:
    """Drop a matching (M/D) or (MM/DD) repeat right after a spelled-out month and day."""

    def replace(match: re.Match[str]) -> str:
        month = _MONTHS[match.group("month").lower()]
        day = int(match.group("day"))
        if int(match.group("num_month")) != month or int(match.group("num_day")) != day:
            return match.group(0)
        spoken = match.group(0)
        spoken = spoken[: spoken.rfind("(")].rstrip()
        return spoken

    return _DATE_PAREN.sub(replace, text or "")


def speak_clock_times(text: str) -> str:
    """Read leftover 24-hour clocks and on-the-hour HH:00 as spoken 12-hour times."""
    source = text or ""

    def replace(match: re.Match[str]) -> str:
        hour = int(match.group("hour"))
        minute = int(match.group("minute"))
        if hour > 23 or minute > 59:
            return match.group(0)
        if _AMPM_AFTER.match(source[match.end() :]):
            return match.group(0)
        if hour < 13 and minute != 0:
            return match.group(0)
        suffix = "AM" if hour < 12 else "PM"
        hour12 = hour % 12 or 12
        if minute == 0:
            return f"{hour12} {suffix}"
        return f"{hour12}:{minute:02d} {suffix}"

    return _CLOCK.sub(replace, source)


def speech_text(text: str) -> str:
    out = strip_redundant_numeric_dates(text or "")
    out = speak_clock_times(out)
    out = _QUOTED_SNAKE.sub(lambda m: m.group("id"), out)
    out = _FILE.sub(lambda m: f"{m.group(1).replace('_', ' ')} dot {_ext(m.group(2))}", out)
    out = _SNAKE.sub(lambda m: m.group(0).replace("_", " "), out)
    out = _UNIT.sub(lambda m: f"{m.group(1)} {UNITS[m.group(2)]}", out)
    out = _PERCENTILE.sub(lambda m: f"P {m.group(1)}", out)
    out = _VERSION.sub(lambda m: f"version {m.group(1)}", out)
    out = re.sub(r"\s*->\s*", " to ", out)
    out = re.sub(r"\s*=>\s*", " gives ", out)
    return re.sub(r"\s+", " ", out).strip()


def _ext(ext: str) -> str:
    return {
        "py": "pie",
        "md": "M D",
        "ts": "T S",
        "tsx": "T S X",
        "js": "J S",
        "yml": "yaml",
        "sh": "S H",
    }.get(ext, ext)


def spoken_for_voice(text: str, locale: str) -> str:
    """Text handed to the voice model. English gets spoken-form rewrites."""
    return clean_spoken_text(speech_text(text) if locale == "en" else text)
