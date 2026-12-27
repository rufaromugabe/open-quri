"""Offline layout detection tests using synthetic frames (no external media)."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from quri_lecture_pipeline.layout import detect_speaker_box, locate_slide

W, H = 640, 360


def _slide_page(seed: int) -> Image.Image:
    """A 16:9 white slide with deterministic dark 'text' blocks."""
    rng = np.random.default_rng(seed)
    img = Image.new("L", (480, 270), 255)
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 20, 300, 45], fill=30)
    for row in range(6):
        y = 70 + row * 30
        x = 50
        while x < 430:
            w = int(rng.integers(12, 48))
            draw.rectangle([x, y, min(x + w, 440), y + 12], fill=int(rng.integers(0, 90)))
            x += w + int(rng.integers(6, 16))
    return img


def _speaker_patch(rng: np.random.Generator, w: int, h: int) -> np.ndarray:
    base = np.zeros((h, w, 3), dtype=np.float32)
    base[..., 0] = 170
    base[..., 1] = 165
    base[..., 2] = 175
    # moving "person"
    cx = int(rng.integers(w // 3, 2 * w // 3))
    cy = int(rng.integers(h // 2, h - 10))
    yy, xx = np.mgrid[0:h, 0:w]
    mask = ((xx - cx) / (w * 0.22)) ** 2 + ((yy - cy) / (h * 0.45)) ** 2 < 1
    base[mask] = [60, 50, 45]
    base += rng.normal(0, 3, base.shape)
    return np.clip(base, 0, 255)


def _compose_inset(page: Image.Image) -> np.ndarray:
    frame = Image.new("RGB", (W, H), (185, 252, 253))
    sw, sh = 470, 264
    frame.paste(page.resize((sw, sh)).convert("RGB"), (160, 4))
    return np.asarray(frame).astype(np.float32)


def _compose_full(page: Image.Image) -> np.ndarray:
    return np.asarray(page.resize((W, H)).convert("RGB")).astype(np.float32)


def test_inset_slide_and_non_overlapping_corner_speaker() -> None:
    page = _slide_page(1)
    frame = _compose_inset(page)
    score, rect = locate_slide(frame, np.asarray(page).astype(np.float32))
    assert score > 0.55
    assert abs(rect.x / W - 160 / W) < 0.02
    assert abs(rect.y / H - 4 / H) < 0.02
    assert abs(rect.width / W - 470 / W) < 0.02
    assert abs(rect.height / H - 264 / H) < 0.02

    rng = np.random.default_rng(7)
    frames = []
    for i in range(12):
        f = _compose_inset(_slide_page(10 + i))
        # speaker box bottom-left, left of the slide (x 0..150, y 262..360)
        f[262:360, 0:150] = _speaker_patch(rng, 150, 98)
        f[262:264, 0:150] = 40  # top border
        f[262:360, 148:150] = 40  # right border
        frames.append(f)
    box = detect_speaker_box(frames)
    assert box is not None
    assert box["x"] < 0.02
    assert abs(box["y"] - 262 / H) < 0.02
    assert abs(box["x"] + box["width"] - 150 / W) < 0.03
    assert box["y"] + box["height"] > 0.97


def test_full_frame_slide_with_overlapping_zoom_speaker() -> None:
    page = _slide_page(2)
    frame = _compose_full(page)
    score, rect = locate_slide(frame, np.asarray(page).astype(np.float32))
    assert score > 0.55
    assert rect.x / W <= 0.02 and rect.y / H <= 0.02
    assert (rect.x + rect.width) / W >= 0.98 and (rect.y + rect.height) / H >= 0.98

    rng = np.random.default_rng(8)
    frames = []
    for i in range(12):
        f = _compose_full(_slide_page(20 + i))
        # Zoom-style tile bottom-right overlapping the slide
        f[250:360, 480:640] = _speaker_patch(rng, 160, 110)
        f[250:252, 480:640] = 20
        f[250:360, 480:482] = 20
        frames.append(f)
    box = detect_speaker_box(frames)
    assert box is not None
    assert abs(box["x"] - 480 / W) < 0.03
    assert abs(box["y"] - 250 / H) < 0.03
    assert box["x"] + box["width"] > 0.97
    assert box["y"] + box["height"] > 0.97


def test_full_frame_slide_without_speaker() -> None:
    page = _slide_page(3)
    score, rect = locate_slide(_compose_full(page), np.asarray(page).astype(np.float32))
    assert score > 0.55
    assert rect.x / W <= 0.02 and rect.y / H <= 0.02

    frames = [_compose_full(_slide_page(30 + i)) for i in range(12)]
    assert detect_speaker_box(frames) is None


@pytest.mark.parametrize("seed", [4, 5])
def test_locate_slide_is_deterministic(seed: int) -> None:
    page = _slide_page(seed)
    frame = _compose_inset(page)
    a = locate_slide(frame, np.asarray(page).astype(np.float32))
    b = locate_slide(frame, np.asarray(page).astype(np.float32))
    assert a == b
