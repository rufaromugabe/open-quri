"""Put the speaker's original audio back where the speech is already English.

The dubbed track has no source audio under it. For each kept English stretch the dubbed
samples are replaced by the original ones at the same time, with short fades at the joins.
The original is levelled to the dubbed speech around it. A neighbouring dubbed line that
runs into the stretch is faded out before it, and the stretch edges are moved outward only
into silence, so no neighbouring speech is cut and no other language leaks in.
"""

from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .pacing import SR, active_db

FADE = 0.04
EDGE_SEARCH = 0.4
SILENCE_MARGIN_DB = 30.0


@dataclass
class KeptSpan:
    start: float
    end: float
    first: int
    last: int


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as handle:
        if handle.getframerate() != SR or handle.getsampwidth() != 2:
            raise ValueError(f"{path.name}: expected 48 kHz 16-bit PCM")
        channels = handle.getnchannels()
        data = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16)
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data.astype(np.float32) / 32768.0


def write_wav(path: Path, audio: np.ndarray) -> None:
    pcm = (np.clip(audio, -1.0, 32767 / 32768) * 32768.0).astype(np.int16)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes(pcm.tobytes())


def _frame_levels(x: np.ndarray, win: float = 0.01) -> np.ndarray:
    n = int(win * SR)
    if len(x) < n:
        return np.array([-120.0])
    m = len(x) // n
    return 10 * np.log10((x[: m * n].reshape(m, n) ** 2).mean(axis=1) + 1e-12)


def _quiet_threshold(*clips: np.ndarray) -> float:
    levels = np.concatenate([_frame_levels(c) for c in clips if len(c)])
    return float(np.percentile(levels, 95) - SILENCE_MARGIN_DB)


def _edge_before(orig: np.ndarray, dub: np.ndarray, start: float, limit: float) -> float:
    # Move the start earlier while both tracks are silent there.
    thr = _quiet_threshold(orig, dub)
    step = 0.01
    t = start
    while t - step >= max(limit, start - EDGE_SEARCH):
        a, b = int((t - step) * SR), int(t * SR)
        # Only the dub has to be silent: the kept speaker may start just before the line.
        if _frame_levels(dub[a:b]).max() > thr:
            break
        t -= step
    return t


def _edge_after(orig: np.ndarray, dub: np.ndarray, end: float, limit: float) -> float:
    thr = _quiet_threshold(orig, dub)
    step = 0.01
    t = end
    while t + step <= min(limit, end + EDGE_SEARCH):
        a, b = int(t * SR), int((t + step) * SR)
        if _frame_levels(dub[a:b]).max() > thr:
            break
        t += step
    return t


def plan_spans(
    lines: list[dict],
    stretches: list,
    placed: list[dict] | None,
    original: np.ndarray,
    dub: np.ndarray,
) -> list[KeptSpan]:
    # Time spans of the kept stretches, adjusted for dubbed lines that drift.
    place = {int(p["idx"]): p for p in placed or []}

    def dubbed_extent(i: int) -> tuple[float, float]:
        p = place.get(i)
        src = (float(lines[i]["start"]), float(lines[i]["end"]))
        if not p or p.get("skipped"):
            return src
        pos = float(p["pos"])
        return min(pos, src[0]), max(pos + float(p.get("heard") or 0.0), src[1])

    spans: list[KeptSpan] = []
    n = len(lines)
    for st in stretches:
        start, end = float(st.start), float(st.end)
        for i in st.lines:
            a, b = dubbed_extent(i)
            start, end = min(start, a), max(end, b)
        prev = st.first - 1
        nxt = st.last + 1
        if prev >= 0:
            limit = max(dubbed_extent(prev)[1], float(lines[prev]["end"]))
            if limit < start:
                start = _edge_before(original, dub, start, limit)
            else:
                # The previous dubbed line runs in: start where the kept speech starts.
                start = max(float(st.start), float(lines[prev]["end"]))
        else:
            start = _edge_before(original, dub, start, 0.0)
        if nxt < n:
            limit = min(dubbed_extent(nxt)[0], float(lines[nxt]["start"]))
            if end < limit:
                end = _edge_after(original, dub, end, limit)
            elif limit > float(st.end) - 0.5:
                end = min(end, max(limit, float(st.end)))
        else:
            end = _edge_after(original, dub, end, len(dub) / SR)
        spans.append(KeptSpan(round(start, 3), round(end, 3), st.first, st.last))
    return spans


def insert_original(
    dub: np.ndarray,
    original: np.ndarray,
    spans: list[KeptSpan],
    *,
    fade: float = FADE,
) -> tuple[np.ndarray, list[dict]]:
    # Replace dub samples inside each span with levelled original audio.
    out = dub.copy()
    n = min(len(dub), len(original))
    report = []
    f = max(1, int(fade * SR))
    ramp = np.linspace(0.0, 1.0, f, dtype=np.float32) ** 0.5
    for span in spans:
        a = max(0, int(span.start * SR))
        b = min(n, int(span.end * SR))
        if b - a < 2 * f:
            continue
        ref = np.concatenate(
            [dub[max(0, a - 20 * SR) : max(0, a - f)], dub[min(n, b + f) : min(n, b + 20 * SR)]]
        )
        ref_db = active_db(ref) if len(ref) else -20.0
        src = original[a:b].copy()
        src_db = active_db(src)
        gain_db = 0.0
        if ref_db > -70 and src_db > -70:
            gain_db = float(np.clip(ref_db - src_db, -12, 12))
        src *= 10 ** (gain_db / 20)
        pre = max(0, a - f)
        if pre < a:
            out[pre:a] = dub[pre:a] * ramp[f - (a - pre) :][::-1]
        src[:f] *= ramp
        src[-f:] *= ramp[::-1]
        out[a:b] = src
        post = min(n, b + f)
        if post > b:
            out[b:post] = dub[b:post] * ramp[: post - b]
        report.append(
            {
                "start": span.start,
                "end": span.end,
                "lines": [span.first, span.last],
                "gain_db": round(gain_db, 2),
            }
        )
    return out, report
