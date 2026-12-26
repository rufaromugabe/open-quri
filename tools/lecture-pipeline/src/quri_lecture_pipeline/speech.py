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
