"""Slide timeline loading and line-to-slide page alignment."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .vtt import TimedCue


@dataclass(frozen=True)
class SlideSegment:
    """A continuous time span where a given 1-based slide page is shown."""

    start: float
    end: float
    page: int


def load_slide_timeline(slides_json_path: Path) -> list[SlideSegment]:
    """Load Booth-compatible slides.json segments into SlideSegment records."""
    raw = json.loads(slides_json_path.read_text(encoding="utf-8"))
    segments: list[SlideSegment] = []
    for item in raw.get("segments", []):
        page = item.get("page")
        if page is None:
            continue
        segments.append(
            SlideSegment(
                start=round(float(item["start"]), 3),
                end=round(float(item["end"]), 3),
                page=int(page),
            )
        )
    segments.sort(key=lambda s: s.start)
    return segments


def map_lines_to_slides(
    cues: list[TimedCue],
    timeline: list[SlideSegment],
) -> list[int | None]:
    """Map each cue to the slide page visible at its midpoint (or overlap maximum)."""
    if not timeline:
        return [None for _ in cues]

    pages: list[int | None] = []
    for cue in cues:
        mid = (cue.start + cue.end) / 2.0
        best_page: int | None = None
        best_overlap = 0.0
        for seg in timeline:
            if seg.start <= mid <= seg.end:
                best_page = seg.page
                break
            overlap = min(cue.end, seg.end) - max(cue.start, seg.start)
            if overlap > best_overlap:
                best_overlap = overlap
                best_page = seg.page
        pages.append(best_page)
    return pages
