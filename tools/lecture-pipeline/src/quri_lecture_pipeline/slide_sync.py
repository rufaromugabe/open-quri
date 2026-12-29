"""Build a slide timeline by matching lecture video frames to the pages of a slide PDF.

1. Sample the video at one frame per second, small and grey.
2. Find the slide rectangle in each frame (the largest bright region at the page aspect).
3. Score that crop against every PDF page with a blurred edge map.
4. A Viterbi pass turns the noisy scores into segments. Stretches where no page matches
   (demos, other windows) are left as gaps, which the player shows as the original video.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from .slides import SlideSegment

ANALYSIS_W = 640
EDGE = (96, 54)
NONE_SCORE = 0.78
# Matching frames to a deck in another language scores lower, so the bar is lower.
CROSS_LANGUAGE_NONE_SCORE = 0.70
SWITCH_PENALTY = 0.45
MIN_SEGMENT = 1.0
SAME_FRAME_SCORE = 0.995


class SlideSyncError(RuntimeError):
    pass


def slide_sync_available() -> bool:
    return all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe", "pdftoppm"))


def _resize(gray: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    image = Image.fromarray(np.asarray(gray, dtype=np.float32), mode="F")
    return np.asarray(image.resize(size, Image.Resampling.BOX), dtype=np.float32)


def _blur(gray: np.ndarray, sigma: float) -> np.ndarray:
    radius = max(1, int(round(3 * sigma)))
    x = np.arange(-radius, radius + 1, dtype=np.float32)
    kernel = np.exp(-(x**2) / (2 * sigma * sigma))
    kernel /= kernel.sum()
    out = np.asarray(gray, dtype=np.float32)
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (radius, radius)
        padded = np.pad(out, pad, mode="edge")
        acc = np.zeros_like(out)
        n = out.shape[axis]
        for i, weight in enumerate(kernel):
            acc += weight * (padded[i : i + n] if axis == 0 else padded[:, i : i + n])
        out = acc
    return out


def _unit(values: np.ndarray) -> np.ndarray:
    flat = values.ravel() - values.mean()
    norm = float(np.linalg.norm(flat))
    return flat / norm if norm > 1e-3 else np.zeros_like(flat)


def edge_feature(gray: np.ndarray) -> np.ndarray:
    """Blurred edge map. Picks the exact page and rejects pages that only share a template."""
    work = _resize(gray, (EDGE[0] * 4, EDGE[1] * 4))
    p = np.pad(work, 1, mode="edge")
    gx = (p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[1:-1, :-2] + p[2:, :-2])
    gy = (p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[:-2, 1:-1] + p[:-2, 2:])
    edges = _blur(np.abs(gx) + np.abs(gy), 3.0)
    return _unit(_resize(edges, EDGE))


def frame_signature(gray: np.ndarray) -> np.ndarray:
    """Edge signature used to skip scoring a held slide twice."""
    return edge_feature(gray)


def find_slide_rect(gray: np.ndarray, aspect: float) -> tuple[int, int, int, int] | None:
    """Largest bright region snapped to the page aspect, as (x, y, w, h)."""
    height, width = gray.shape
    bright = Image.fromarray(((gray > 150) * 255).astype(np.uint8))
    small = bright.resize((width // 4, height // 4), Image.Resampling.BOX)
    closed = small.point(lambda v: 255 if v > 64 else 0).filter(ImageFilter.MaxFilter(5))
    closed = closed.filter(ImageFilter.MinFilter(5))
    mask = np.asarray(closed) > 0
    rows = np.where(mask.mean(axis=1) >= 0.3)[0]
    if rows.size < 5:
        return None
    band = mask[rows[0] : rows[-1] + 1]
    cols = np.where(band.mean(axis=0) >= 0.5)[0]
    if cols.size < 5:
        return None
    inner = mask[:, cols[0] : cols[-1] + 1]
    rows = np.where(inner.mean(axis=1) >= 0.5)[0]
    if rows.size < 5:
        return None
    x, y = int(cols[0]) * 4, int(rows[0]) * 4
    w, h = int(cols[-1] - cols[0] + 1) * 4, int(rows[-1] - rows[0] + 1) * 4
    if w * h < 0.18 * width * height:
        return None
    if w / h > aspect:
        new_w = round(h * aspect)
        x += (w - new_w) // 2
        w = new_w
    else:
        new_h = round(w / aspect)
        # Slide shows put chrome above the slide, rarely below. Keep the bottom edge.
        y += h - new_h
        h = new_h
    if w * h < 0.15 * width * height:
        return None
    return x, y, w, h


def viterbi(
    scores: np.ndarray, none_score: float = NONE_SCORE, penalty: float = SWITCH_PENALTY
) -> list[int | None]:
    """scores: (T, P) correlations. Returns a 0-based page index or None per sample."""
    steps, pages = scores.shape
    states = pages + 1
    emit = np.concatenate([scores, np.full((steps, 1), none_score)], axis=1)
    best = emit[0].copy()
    back = np.zeros((steps, states), dtype=np.int32)
    for t in range(1, steps):
        leader = int(np.argmax(best))
        switch = best[leader] - penalty
        choose = switch > best
        back[t] = np.where(choose, leader, np.arange(states))
        best = np.where(choose, switch, best) + emit[t]
    path = [int(np.argmax(best))]
    for t in range(steps - 1, 0, -1):
        path.append(int(back[t][path[-1]]))
    path.reverse()
    return [None if state == pages else state for state in path]


def segments_from_labels(
    times: list[float], labels: list[int | None], step: float, end: float
) -> list[SlideSegment]:
    runs: list[list] = []
    for t, label in zip(times, labels, strict=True):
        page = None if label is None else label + 1
        if runs and runs[-1][2] == page:
            continue
        if runs:
            runs[-1][1] = t
        runs.append([t if runs else 0.0, t + step, page])
    if runs:
        runs[-1][1] = end
    out: list[SlideSegment] = []
    for start, stop, page in runs:
        if page is None or stop - start < MIN_SEGMENT:
            continue
        if out and out[-1].page == page and start - out[-1].end <= MIN_SEGMENT:
            out[-1] = SlideSegment(out[-1].start, round(stop, 3), page)
            continue
        out.append(SlideSegment(round(start, 3), round(stop, 3), page))
    return out


def render_pages(pdf: Path, folder: Path) -> list[np.ndarray]:
    subprocess.run(
        ["pdftoppm", "-gray", "-png", "-scale-to", str(ANALYSIS_W), str(pdf), str(folder / "p")],
        capture_output=True,
    )
    files = sorted(folder.glob("p-*.png"), key=lambda f: int(f.stem.split("-")[-1]))
    if not files:
        raise SlideSyncError(f"Could not render {pdf.name}.")
    return [np.asarray(Image.open(f).convert("L")) for f in files]


def sample_frames(video: Path, fps: float):
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "json",
            str(video),
        ],
        capture_output=True,
        text=True,
    )
    try:
        stream = json.loads(probe.stdout)["streams"][0]
    except (json.JSONDecodeError, KeyError, IndexError) as exc:
        raise SlideSyncError(f"Could not read video stream of {video.name}.") from exc
    out_h = int(round(int(stream["height"]) * ANALYSIS_W / int(stream["width"]) / 2) * 2)
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(video),
            "-an",
            "-vf",
            f"fps={fps},scale={ANALYSIS_W}:{out_h}:flags=area,format=gray",
            "-f",
            "rawvideo",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    size = ANALYSIS_W * out_h
    index = 0
    assert process.stdout is not None
    try:
        while True:
            chunk = process.stdout.read(size)
            if len(chunk) < size:
                break
            yield index / fps, np.frombuffer(chunk, np.uint8).reshape(out_h, ANALYSIS_W)
            index += 1
    finally:
        process.stdout.close()
        process.wait()


def _region_rect(region: dict[str, float], width: int, height: int) -> tuple[int, int, int, int]:
    x = int(round(region["x"] * width))
    y = int(round(region["y"] * height))
    w = max(1, min(width - x, int(round(region["width"] * width))))
    h = max(1, min(height - y, int(round(region["height"] * height))))
    return x, y, w, h


def score_frames(
    frames,
    pages: list[np.ndarray],
    slide_region: dict[str, float] | None = None,
) -> tuple[list[float], np.ndarray]:
    feats = np.stack([edge_feature(page) for page in pages])
    aspect = pages[0].shape[1] / pages[0].shape[0]
    times: list[float] = []
    rows: list[np.ndarray] = []
    previous = None
    for t, frame in frames:
        times.append(t)
        signature = frame_signature(frame)
        if previous is not None and float((previous * signature).sum()) >= SAME_FRAME_SCORE:
            rows.append(rows[-1])
            continue
        previous = signature
        height, width = frame.shape
        candidates = []
        if slide_region:
            candidates.append(_region_rect(slide_region, width, height))
        found = find_slide_rect(frame, aspect)
        if found and found not in candidates:
            candidates.append(found)
        best = np.full(len(pages), -1.0, dtype=np.float32)
        for x, y, w, h in candidates:
            scores = (feats @ edge_feature(frame[y : y + h, x : x + w])).astype(np.float32)
            if scores.max() > best.max():
                best = scores
        rows.append(best)
    if not times:
        raise SlideSyncError("Could not read frames from the video.")
    return times, np.stack(rows)


def build_slide_timeline(
    video: Path,
    pdf: Path,
    *,
    duration: float | None = None,
    same_language: bool = True,
    slide_region: dict[str, float] | None = None,
    fps: float = 1.0,
) -> list[SlideSegment]:
    """Match the video against the PDF and return the slide timeline."""
    with tempfile.TemporaryDirectory(prefix="quri-slides-") as tmp:
        pages = render_pages(pdf, Path(tmp))
    times, scores = score_frames(sample_frames(video, fps), pages, slide_region)
    none_score = NONE_SCORE if same_language else CROSS_LANGUAGE_NONE_SCORE
    labels = viterbi(scores, none_score, SWITCH_PENALTY * min(1.0, fps / 2.0))
    end = duration if duration else times[-1] + 1 / fps
    return segments_from_labels(times, labels, 1 / fps, end)


def slide_texts(pdf: Path) -> dict[int, str]:
    """Text of each PDF page, for translation context. Empty when pdftotext is unavailable."""
    if not shutil.which("pdftotext"):
        return {}
    proc = subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"], capture_output=True)
    if proc.returncode != 0:
        return {}
    pages = proc.stdout.decode("utf-8", "replace").split("\f")
    return {i: " ".join(text.split()) for i, text in enumerate(pages, start=1) if text.strip()}
