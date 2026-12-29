"""Slide sync tests on synthetic frames and the bundled demo recording."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from quri_lecture_pipeline.slide_sync import (
    build_slide_timeline,
    find_slide_rect,
    score_frames,
    segments_from_labels,
    slide_sync_available,
    viterbi,
)

DEMO = Path(__file__).resolve().parents[3] / "seed" / "demo-recording"


def _page(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    page = np.full((360, 640), 245, dtype=np.uint8)
    for _ in range(12):
        x, y = int(rng.integers(20, 480)), int(rng.integers(20, 300))
        page[y : y + 30, x : x + int(rng.integers(40, 140))] = 30
    return page


def test_matches_pages_and_leaves_gaps() -> None:
    pages = [_page(1), _page(2), _page(3)]
    frames = []
    for t in range(30):
        frame = pages[t // 10] if t < 20 else np.full((360, 640), 20, dtype=np.uint8)
        frames.append((float(t), frame))
    times, scores = score_frames(frames, pages)
    timeline = segments_from_labels(times, viterbi(scores, penalty=0.2), 1.0, 30.0)
    assert [(s.start, s.end, s.page) for s in timeline] == [(0.0, 10.0, 1), (10.0, 20.0, 2)]


def test_finds_inset_slide() -> None:
    frame = np.full((360, 640), 20, dtype=np.uint8)
    frame[40:280, 160:587] = 240
    rect = find_slide_rect(frame, 16 / 9)
    assert rect is not None
    x, y, w, h = rect
    assert abs(x - 160) <= 8 and abs(y - 40) <= 8 and abs(w - 427) <= 12 and abs(h - 240) <= 8


@pytest.mark.skipif(not (slide_sync_available() and DEMO.is_dir()), reason="needs ffmpeg/poppler")
def test_demo_recording_timeline() -> None:
    expected = json.loads((DEMO / "recording.json").read_text(encoding="utf-8"))
    timeline = build_slide_timeline(
        DEMO / "original-ja.mp4", DEMO / "slides-ja.pdf", duration=expected["duration"]
    )
    assert [(s.start, s.page) for s in timeline] == [
        (s["start"], s["page"]) for s in expected["slideTimeline"]
    ]
