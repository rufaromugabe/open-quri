"""Automatic detection of the slide rectangle and speaker camera box in a lecture video.

Uses ffmpeg (frame extraction) and pdftoppm (PDF rendering) plus numpy/Pillow. When any of
these is unavailable, detection is skipped and the recording is exported without layout hints.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

try:  # optional heavy deps
    import numpy as np
    from PIL import Image
except ImportError:  # pragma: no cover
    np = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]

from .slides import SlideSegment

FULL_FRAME = {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0}
_MATCH_THRESHOLD = 0.55
_COARSE_WIDTH = 320


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height


def detection_available() -> bool:
    return (
        np is not None
        and shutil.which("ffmpeg") is not None
        and shutil.which("pdftoppm") is not None
    )


def _extract_frame(video: Path, t: float, out: Path) -> np.ndarray | None:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-ss",
            f"{max(t, 0.0):.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            str(out),
        ],
        capture_output=True,
    )
    if proc.returncode != 0 or not out.is_file():
        return None
    return np.asarray(Image.open(out).convert("RGB")).astype(np.float32)


def _render_pdf_page(pdf: Path, page: int, width: int, prefix: Path) -> np.ndarray | None:
    subprocess.run(
        [
            "pdftoppm",
            "-f",
            str(page),
            "-l",
            str(page),
            "-png",
            "-scale-to-x",
            str(width),
            "-scale-to-y",
            "-1",
            str(pdf),
            str(prefix),
        ],
        capture_output=True,
    )
    files = sorted(prefix.parent.glob(prefix.name + "*.png"))
    if not files:
        return None
    return np.asarray(Image.open(files[0]).convert("L")).astype(np.float32)


def _gray(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def _resize(img: np.ndarray, w: int, h: int) -> np.ndarray:
    w = max(1, w)
    h = max(1, h)
    return np.asarray(
        Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)
    ).astype(np.float32)


def _ncc_map(img: np.ndarray, tpl: np.ndarray) -> np.ndarray:
    """Normalized cross-correlation of tpl over img at every valid offset."""
    H, W = img.shape
    h, w = tpl.shape
    t = tpl - tpl.mean()
    tn = float(np.sqrt((t * t).sum())) + 1e-6
    corr = np.fft.irfft2(np.fft.rfft2(img) * np.conj(np.fft.rfft2(t, s=(H, W))), s=(H, W))
    corr = corr[: H - h + 1, : W - w + 1]
    ii = np.cumsum(np.cumsum(img, 0), 1)
    ii2 = np.cumsum(np.cumsum(img * img, 0), 1)

    def window_sum(integral: np.ndarray) -> np.ndarray:
        p = np.pad(integral, ((1, 0), (1, 0)))
        return p[h:, w:] - p[:-h, w:] - p[h:, :-w] + p[:-h, :-w]

    n = h * w
    var = window_sum(ii2) - window_sum(ii) ** 2 / n
    # Flat windows (uniform background) carry no structure; ignore them.
    valid = var > max(1.0, 0.5 * n)
    return np.where(valid, corr / (np.sqrt(np.maximum(var, 1e-9)) * tn), 0.0)


def _best_match(
    frame_gray: np.ndarray,
    page: np.ndarray,
    scales: list[float],
    offsets: tuple[int, int] | None = None,
):
    """Return (score, x, y, w, h) of the best placement of page in frame over candidate widths."""
    H, W = frame_gray.shape
    aspect = page.shape[0] / page.shape[1]
    best = None
    for wf in scales:
        tw = int(round(wf * W))
        th = int(round(tw * aspect))
        if tw < 8 or th < 8 or tw > W or th > H:
            continue
        tpl = _resize(page, tw, th)
        if float(tpl.std()) < 2.0:
            continue
        m = _ncc_map(frame_gray, tpl)
        if offsets is not None:
            cx, cy = offsets
            y0, y1 = max(0, cy - 6), min(m.shape[0], cy + 7)
            x0, x1 = max(0, cx - 6), min(m.shape[1], cx + 7)
            sub = m[y0:y1, x0:x1]
            if sub.size == 0:
                continue
            idx = np.unravel_index(int(np.argmax(sub)), sub.shape)
            score, y, x = float(sub[idx]), int(idx[0] + y0), int(idx[1] + x0)
        else:
            idx = np.unravel_index(int(np.argmax(m)), m.shape)
            score, y, x = float(m[idx]), int(idx[0]), int(idx[1])
        if best is None or score > best[0]:
            best = (score, x, y, tw, th)
    return best


def locate_slide(frame_rgb: np.ndarray, page: np.ndarray) -> tuple[float, Rect] | None:
    """Locate a rendered PDF page inside a video frame (coarse-to-fine)."""
    frame = _gray(frame_rgb)
    H, W = frame.shape
    scale = _COARSE_WIDTH / W
    small = _resize(frame, _COARSE_WIDTH, int(round(H * scale)))
    coarse = _best_match(small, page, [round(0.2 + 0.01 * i, 3) for i in range(81)])
    if coarse is None:
        return None
    # Refine at full resolution around the coarse estimate.
    cx, cy, cw = coarse[1], coarse[2], coarse[3]
    full_w = cw / scale
    scales = [full_w / W + 0.002 * k for k in range(-8, 9)]
    refined = _best_match(
        frame, page, scales, offsets=(int(round(cx / scale)), int(round(cy / scale)))
    )
    if refined is None:
        refined = (
            coarse[0],
            int(round(cx / scale)),
            int(round(cy / scale)),
            int(round(cw / scale)),
            int(round(coarse[5] / scale)),
        )
    score, x, y, w, h = refined
    if coarse[0] > score:
        score = coarse[0]
    return score, Rect(x, y, w, h)


def _background_region(frame_rgb: np.ndarray) -> Rect | None:
    """Fallback: bounding box of content that differs from the frame border colour."""
    H, W, _ = frame_rgb.shape
    border = np.concatenate(
        [
            frame_rgb[:4].reshape(-1, 3),
            frame_rgb[-4:].reshape(-1, 3),
            frame_rgb[:, :4].reshape(-1, 3),
            frame_rgb[:, -4:].reshape(-1, 3),
        ]
    )
    bg = np.median(border, axis=0)
    fg = np.abs(frame_rgb - bg).sum(axis=2) > 40
    cols = np.where(fg.mean(axis=0) > 0.3)[0]
    rows = np.where(fg.mean(axis=1) > 0.3)[0]
    if cols.size == 0 or rows.size == 0:
        return None
    return Rect(
        int(cols[0]), int(rows[0]), int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1)
    )


def _is_inset(rect: Rect, W: int, H: int) -> bool:
    """True when a clear background margin surrounds the content on at least two sides."""
    margins = [rect.x / W, rect.y / H, (W - rect.right) / W, (H - rect.bottom) / H]
    return sum(1 for m in margins if m > 0.03) >= 2


def _normalize(rect: Rect, W: int, H: int) -> dict[str, float]:
    x = rect.x / W
    y = rect.y / H
    w = rect.width / W
    h = rect.height / H
    if x <= 0.02 and y <= 0.02 and x + w >= 0.98 and y + h >= 0.98:
        return dict(FULL_FRAME)
    return {"x": round(x, 6), "y": round(y, 6), "width": round(w, 6), "height": round(h, 6)}


def _sample_segments(timeline: list[SlideSegment], limit: int = 4) -> list[SlideSegment]:
    segs = [s for s in timeline if s.end - s.start > 1.0] or list(timeline)
    segs = sorted(segs, key=lambda s: s.end - s.start, reverse=True)[:limit]
    return sorted(segs, key=lambda s: s.start)


def detect_slide_region(
    video: Path, pdf: Path, timeline: list[SlideSegment], tmp: Path
) -> tuple[dict[str, float] | None, tuple[int, int] | None]:
    matches: list[Rect] = []
    fallbacks: list[Rect] = []
    size = None
    for i, seg in enumerate(_sample_segments(timeline)):
        t = (seg.start + seg.end) / 2
        frame = _extract_frame(video, t, tmp / f"slide_{i}.png")
        if frame is None:
            continue
        H, W, _ = frame.shape
        size = (W, H)
        page = _render_pdf_page(pdf, seg.page, 640, tmp / f"page_{i}")
        if page is not None:
            found = locate_slide(frame, page)
            if found is not None and found[0] >= _MATCH_THRESHOLD:
                matches.append(found[1])
                continue
        region = _background_region(frame)
        if (
            region is not None
            and _is_inset(region, frame.shape[1], frame.shape[0])
            and region.width < 0.95 * frame.shape[1]
        ):
            fallbacks.append(region)
    if size is None:
        return None, None
    W, H = size
    chosen = matches or fallbacks
    if not chosen:
        return dict(FULL_FRAME), size
    med = Rect(
        int(np.median([r.x for r in chosen])),
        int(np.median([r.y for r in chosen])),
        int(np.median([r.width for r in chosen])),
        int(np.median([r.height for r in chosen])),
    )
    return _normalize(med, W, H), size


def _segments(mask: np.ndarray, gap: int = 6) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    start: int | None = None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        if (not v or i == len(mask) - 1) and start is not None:
            end = i if not v else i + 1
            if out and start - out[-1][1] <= gap:
                out[-1] = (out[-1][0], end)
            else:
                out.append((start, end))
            start = None
    return out


def detect_speaker_box(
    frames: list[np.ndarray],
) -> dict[str, float] | None:
    """Detect a persistent rectangular camera box with motion inside it."""
    if len(frames) < 4:
        return None
    grays = np.stack([_gray(f) for f in frames])
    H, W = grays.shape[1:]
    gx = np.abs(np.diff(grays, axis=2))
    gy = np.abs(np.diff(grays, axis=1))
    vpers = (gx > 20).mean(axis=0)  # persistent vertical edges, indexed [y, x]
    hpers = (gy > 20).mean(axis=0)  # persistent horizontal edges, indexed [y, x]
    motion = (np.abs(np.diff(grays, axis=0)) > 12).mean(axis=0)

    min_len_h = max(24, int(0.06 * W))
    min_len_v = max(24, int(0.06 * H))
    hlines: list[tuple[int, int, int]] = []  # y, x0, x1
    for y in range(hpers.shape[0]):
        for x0, x1 in _segments(hpers[y] > 0.75):
            if x1 - x0 >= min_len_h:
                hlines.append((y, x0, x1))
    vlines: list[tuple[int, int, int]] = []  # x, y0, y1
    for x in range(vpers.shape[1]):
        for y0, y1 in _segments(vpers[:, x] > 0.75):
            if y1 - y0 >= min_len_v:
                vlines.append((x, y0, y1))

    candidates: list[tuple[float, Rect]] = []
    tol = max(8, int(0.025 * W))
    for y, x0, x1 in hlines:
        # vertical sides starting near this horizontal edge
        left = [
            v for v in vlines if abs(v[0] - x0) <= tol and v[1] <= y + tol and v[2] >= y + min_len_v
        ]
        right = [
            v for v in vlines if abs(v[0] - x1) <= tol and v[1] <= y + tol and v[2] >= y + min_len_v
        ]
        # sides may be partly hidden by the speaker; accept a side touching the frame edge too
        if not left and x0 <= tol:
            left = [(0, y, H)]
        if not right and x1 >= W - tol:
            right = [(W - 1, y, H)]
        for lv in left:
            for rv in right:
                bottom = min(lv[2], rv[2])
                # extend to frame bottom if the side reaches close to it
                if bottom >= H - tol - 2:
                    bottom = H
                top = y
                rect = Rect(min(lv[0], x0), top, max(rv[0], x1) - min(lv[0], x0) + 1, bottom - top)
                if rect.width < 0.06 * W or rect.height < 0.06 * H:
                    continue
                if rect.width > 0.6 * W or rect.height > 0.75 * H:
                    continue
                # must touch a frame edge or corner area (camera tiles sit at edges)
                touches_edge = (
                    rect.x <= tol
                    or rect.y <= tol
                    or rect.right >= W - tol
                    or rect.bottom >= H - tol
                )
                if not touches_edge:
                    continue
                inner = motion[rect.y + 2 : rect.bottom - 2, rect.x + 2 : rect.right - 2]
                if inner.size == 0 or float((inner > 0.15).mean()) < 0.03:
                    continue
                candidates.append((float(inner.mean()), rect))
    if not candidates:
        return None
    # Prefer the candidate with most interior motion; merge near-duplicate edges by choosing largest area among ties.
    candidates.sort(key=lambda c: (c[0], c[1].width * c[1].height), reverse=True)
    rect = candidates[0][1]
    return {
        "x": round(rect.x / W, 6),
        "y": round(rect.y / H, 6),
        "width": round(rect.width / W, 6),
        "height": round(rect.height / H, 6),
    }


def detect_layout(
    video: Path,
    pdf: Path | None,
    timeline: list[SlideSegment],
    duration: float | None = None,
) -> tuple[dict[str, float] | None, dict[str, float] | None]:
    """Return (slideRegion, speakerBox) detected from the source video and slide PDF."""
    if not detection_available() or not video.is_file():
        return None, None
    with tempfile.TemporaryDirectory(prefix="quri-layout-") as tmpdir:
        tmp = Path(tmpdir)
        slide_region = None
        if pdf is not None and pdf.is_file():
            slide_region, _ = detect_slide_region(video, pdf, timeline, tmp)
        if duration is None or duration <= 0:
            duration = max((s.end for s in timeline), default=60.0)
        times = np.linspace(0.03 * duration, 0.97 * duration, 16)
        frames = []
        for i, t in enumerate(times):
            f = _extract_frame(video, float(t), tmp / f"spk_{i}.png")
            if f is not None:
                frames.append(f)
        speaker = detect_speaker_box(frames)
    return slide_region, speaker
