"""Automatic voice references: one clean clip per speaker, cut from the lecture itself.

For each diarized speaker it keeps continuous single-speaker stretches of about 6-15 s (pauses
under half a second, no overlap with anyone else), drops noise, music and clipped audio, and
prefers the stretch that sounds like that speaker's usual voice (a cheap mel embedding). The cut
is trimmed and normalised to -20 LUFS at 48 kHz. A speaker with under MIN_SPEECH seconds of
clean speech gets a stock voice instead. There is no manual clip selection.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SR = 16_000
MIN_SPEECH = 8.0  # seconds of labelled speech a speaker needs before we clone them
MIN_WINDOW = 6.0
MAX_WINDOW = 15.0  # IndexTTS reads at most 15 s of a prompt
MAX_GAP = 0.5  # a longer pause is a new stretch, not one continuous reference
MAX_SCORED = 240  # grid slices scored per speaker; every 6-15 s line is scored on top of this
TARGET_LUFS = -20.0
OUT_SR = 48_000  # IndexTTS does the only resample
STOCK_VOICES = (
    11  # IndexTTS demo voices voice_01..09, 11, 12 (the worker maps 1..11 to those files)
)


@dataclass
class Candidate:
    pieces: list[tuple[float, float]]  # (start, end) on the lecture clock
    metrics: dict = field(default_factory=dict)
    score: float = 0.0
    joined: bool = False

    @property
    def start(self) -> float:
        return self.pieces[0][0]

    @property
    def duration(self) -> float:
        return sum(b - a for a, b in self.pieces)

    def as_json(self) -> dict:
        return {
            "start": round(self.start, 3),
            "duration": round(self.duration, 3),
            "pieces": [[round(a, 3), round(b, 3)] for a, b in self.pieces],
            "score": round(self.score, 2),
            "joined": self.joined,
            "metrics": self.metrics,
        }


class WavReader:
    """Random access to a PCM wav (the lecture's audio.wav), resampled to 16 kHz mono float32."""

    def __init__(self, path: Path):
        self.path = Path(path)
        with wave.open(str(self.path), "rb") as handle:
            self.rate = handle.getframerate()
            self.channels = handle.getnchannels()
            self.width = handle.getsampwidth()
            self.frames = handle.getnframes()
        if self.width != 2:
            raise ValueError("audio.wav must be 16-bit PCM")

    @property
    def duration(self) -> float:
        return self.frames / float(self.rate)

    def read(self, start: float, end: float, rate: int = SR) -> np.ndarray:
        a = max(0, int(start * self.rate))
        b = min(self.frames, int(end * self.rate))
        if b <= a:
            return np.zeros(0, dtype=np.float32)
        with wave.open(str(self.path), "rb") as handle:
            handle.setpos(a)
            raw = handle.readframes(b - a)
        x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if self.channels > 1:
            x = x.reshape(-1, self.channels).mean(axis=1)
        return resample(x, self.rate, rate)


def resample(x: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or x.size == 0:
        return x.astype(np.float32)
    if src % dst == 0:
        k = src // dst
        m = x.size // k
        return x[: m * k].reshape(m, k).mean(axis=1).astype(np.float32)
    n = int(round(x.size * dst / src))
    return np.interp(np.linspace(0, x.size - 1, n), np.arange(x.size), x).astype(np.float32)


def _frames(x: np.ndarray, n: int, hop: int) -> np.ndarray:
    if x.size < n:
        return np.zeros((0, n), dtype=np.float32)
    count = 1 + (x.size - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(count)[:, None]
    return x[idx]


def pitch_track(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """F0 (Hz) of the clearly voiced 40 ms frames, by autocorrelation (FFT, vectorised)."""
    n, hop = int(0.04 * sr), int(0.02 * sr)
    fr = _frames(x, n, hop)
    if not len(fr):
        return np.zeros(0)
    fr = fr - fr.mean(axis=1, keepdims=True)
    loud = np.sqrt((fr**2).mean(axis=1)) >= 0.01
    fr = fr[loud]
    if not len(fr):
        return np.zeros(0)
    spec = np.fft.rfft(fr, 2 * n, axis=1)
    ac = np.fft.irfft(np.abs(spec) ** 2, axis=1)[:, :n]
    lo, hi = int(sr / 400), int(sr / 70)
    lag = lo + np.argmax(ac[:, lo:hi], axis=1)
    peak = ac[np.arange(len(ac)), lag]
    ok = (ac[:, 0] > 0) & (peak / np.maximum(ac[:, 0], 1e-12) > 0.45)
    return sr / lag[ok].astype(np.float64)


def _flatness(x: np.ndarray, sr: int = SR) -> float:
    """Mean spectral flatness of the loud frames. Speech is low; noise and music are high."""
    n, hop = int(0.03 * sr), int(0.015 * sr)
    fr = _frames(x, n, hop)
    if not len(fr):
        return 1.0
    rms = np.sqrt((fr**2).mean(axis=1))
    loud = fr[rms >= max(0.01, float(np.percentile(rms, 60)))]
    if not len(loud):
        return 1.0
    mag = np.abs(np.fft.rfft(loud * np.hanning(n), axis=1)) + 1e-12
    flat = np.exp(np.log(mag).mean(axis=1)) / mag.mean(axis=1)
    return float(np.mean(flat))


def metrics(x: np.ndarray, sr: int = SR) -> dict:
    empty = {
        "active_db": -90.0,
        "snr": 0.0,
        "peak": -90.0,
        "f0_sd": 0.0,
        "voiced": 0.0,
        "flatness": 1.0,
        "pause": 0.0,
        "duty": 0.0,
    }
    if x.size < sr:
        return empty
    fr = int(0.02 * sr)
    m = x.size // fr
    rms = np.sqrt((x[: m * fr].reshape(m, fr) ** 2).mean(axis=1)) + 1e-9
    db = 20 * np.log10(rms)
    top = float(np.percentile(db, 90))
    active = db[db > top - 20]
    noise = float(np.percentile(db, 10))
    peak = float(20 * np.log10(np.abs(x).max() + 1e-9))
    f0 = pitch_track(x, sr)
    f0_sd = float(np.std(12 * np.log2(f0 / np.median(f0)))) if f0.size > 40 else 0.0
    voiced = float(f0.size * 0.02 / (x.size / sr))
    quiet = db < (top - 25)
    longest, run = 0, 0
    for flag in quiet:
        run = run + 1 if flag else 0
        longest = max(longest, run)
    return {
        "active_db": round(float(active.mean()), 2),
        "snr": round(top - noise, 2),
        "peak": round(peak, 2),
        "f0_sd": round(f0_sd, 2),
        "voiced": round(voiced, 3),
        "flatness": round(_flatness(x, sr), 3),
        "pause": round(longest * 0.02, 3),
        "duty": round(float(np.mean(db > top - 18)), 3),
    }


def score(m: dict) -> float:
    """Clean continuous speech first. Clipped audio, noise and long holes inside the clip sink."""
    value = (
        1.15 * min(float(m["snr"]), 45.0)
        + 12.0 * float(m["voiced"])
        + 6.0 * float(m.get("duty", 0.7))
        + 0.15 * max(-40.0, float(m["active_db"]))
    )
    if float(m.get("flatness", 0.0)) > 0.35:
        value -= 40.0
    if float(m.get("pause", 0.0)) > 0.6:
        value -= 12.0
    if float(m["peak"]) > -1.0:
        value -= 100.0
    return float(value)


def usable(m: dict) -> bool:
    """A prompt IndexTTS can actually clone: speech, not noise, music, laughter-like bursts or a clipped peak."""
    return (
        m["snr"] >= 14.0
        and m["voiced"] >= 0.32
        and m["active_db"] > -45.0
        and m.get("flatness", 1.0) <= 0.35
        and m.get("pause", 0.0) <= 0.85
        and m.get("duty", 0.0) >= 0.36
        and m["peak"] <= -1.0
    )


def speaker_rows(rows: list[dict]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for k, row in enumerate(rows):
        out.setdefault(row.get("speaker") or "Speaker", []).append(k)
    return out


def _name(row: dict) -> str:
    return row.get("speaker") or "Speaker"


def _spans(rows: list[dict], speaker: str) -> list[tuple[float, float]]:
    out = []
    for row in rows:
        if _name(row) != speaker:
            continue
        a, b = float(row["start"]), float(row["end"])
        if b > a + 0.05:
            out.append((a, b))
    return out


def _others(rows: list[dict], speaker: str) -> list[tuple[float, float]]:
    return [
        (a, b)
        for name in {_name(r) for r in rows}
        if name != speaker
        for a, b in _spans(rows, name)
    ]


def _overlap_seconds(a: float, b: float, others: list[tuple[float, float]]) -> float:
    return sum(max(0.0, min(b, o1) - max(a, o0)) for o0, o1 in others)


def _subtract(a: float, b: float, others: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Cut out other speakers. Overlaps under 50 ms are diarization jitter and stay."""
    pieces = [(a, b)]
    for o0, o1 in others:
        nxt: list[tuple[float, float]] = []
        for c0, c1 in pieces:
            left, right = max(c0, o0), min(c1, o1)
            if right - left < 0.05:
                nxt.append((c0, c1))
                continue
            if left - c0 >= 0.05:
                nxt.append((c0, left))
            if c1 - right >= 0.05:
                nxt.append((right, c1))
        pieces = nxt
    return pieces


def _regions(
    spans: list[tuple[float, float]], others: list[tuple[float, float]]
) -> list[tuple[float, float]]:
    """Continuous same-speaker audio. A pause over MAX_GAP, or someone else in the gap, starts a new region."""
    merged: list[tuple[float, float]] = []
    for a, b in spans:
        for p0, p1 in _subtract(a, b, others):
            if (
                merged
                and p0 - merged[-1][1] <= MAX_GAP
                and _overlap_seconds(merged[-1][1], p0, others) < 0.05
            ):
                merged[-1] = (merged[-1][0], max(merged[-1][1], p1))
            else:
                merged.append((p0, p1))
    return [(a, b) for a, b in merged if b - a >= 0.4]


def _slices(a: float, b: float, starts: list[float]) -> list[tuple[float, float]]:
    """One clip when the stretch is already 6-15 s; otherwise ~12 s slices from line boundaries and the tail."""
    dur = b - a
    if dur < MIN_WINDOW:
        return []
    if dur <= MAX_WINDOW:
        return [(a, b)]
    points = [s for s in starts if a - 0.02 <= s <= b - MIN_WINDOW]
    if not points or points[0] - a > 0.3:
        points = [a, *points]
    out: list[tuple[float, float]] = []
    for s in points:
        end = min(b, s + 12.0)
        if MIN_WINDOW <= end - s <= MAX_WINDOW:
            out.append((s, end))
    tail = (max(a, b - 12.0), b)
    if MIN_WINDOW <= tail[1] - tail[0] <= MAX_WINDOW:
        out.append(tail)
    return out


def _dedupe(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(spans):
        if out and abs(out[-1][0] - a) < 0.3 and abs(out[-1][1] - b) < 0.3:
            continue
        out.append((round(a, 3), round(b, 3)))
    return out


def _spread(items: list, limit: int) -> list:
    if len(items) <= limit:
        return items
    picks = np.linspace(0, len(items) - 1, limit).round().astype(int)
    return [items[k] for k in sorted({int(i) for i in picks})]


def candidate_spans(rows: list[dict], speaker: str) -> list[tuple[float, float]]:
    spans = _spans(rows, speaker)
    others = _others(rows, speaker)
    exact = [
        (a, b)
        for a, b in spans
        if MIN_WINDOW <= b - a <= MAX_WINDOW and _overlap_seconds(a, b, others) < 0.05
    ]
    sliced: list[tuple[float, float]] = []
    for a, b in _regions(spans, others):
        sliced.extend(_slices(a, b, [s for s, _ in spans]))
    # Cap grid slices so long lectures do not score thousands of windows.
    sliced = _spread(_dedupe(sliced), MAX_SCORED)
    return _dedupe(exact + sliced)


def windows(rows: list[dict], speaker: str) -> list[Candidate]:
    """Continuous same-speaker windows of 6-15 s. Nothing that overlaps another speaker."""
    return [Candidate([(a, b)]) for a, b in candidate_spans(rows, speaker)]


def _trim_bounds(x: np.ndarray, sr: int = SR) -> tuple[int, int]:
    """Drop leading or trailing silence longer than 150 ms. Short fades at the edge stay."""
    if x.size < int(0.2 * sr):
        return 0, int(x.size)
    fr = max(1, int(0.02 * sr))
    m = x.size // fr
    if m < 4:
        return 0, int(x.size)
    rms = np.sqrt((x[: m * fr].reshape(m, fr) ** 2).mean(axis=1)) + 1e-12
    db = 20 * np.log10(rms)
    thr = max(float(np.percentile(db, 90)) - 30.0, -50.0)
    idx = np.flatnonzero(db > thr)
    if idx.size == 0:
        return 0, int(x.size)
    a = max(0, int(idx[0]) - 2)
    b = min(m, int(idx[-1]) + 3)
    if a * 0.02 < 0.15:
        a = 0
    if (m - b) * 0.02 < 0.15:
        b = m
    return a * fr, min(int(x.size), b * fr)


_MEL: tuple | None = None


def _mel_bank(sr: int = SR, n_fft: int = 512, n_mels: int = 24) -> np.ndarray:
    global _MEL
    key = (sr, n_fft, n_mels)
    if _MEL is not None and _MEL[0] == key:
        return _MEL[1]

    def hz_mel(hz: float) -> float:
        return 2595.0 * np.log10(1.0 + hz / 700.0)

    def mel_hz(mel: np.ndarray) -> np.ndarray:
        return 700.0 * (10 ** (mel / 2595.0) - 1.0)

    edges = mel_hz(np.linspace(hz_mel(80.0), hz_mel(min(7000.0, sr / 2 - 100)), n_mels + 2))
    freqs = np.linspace(0, sr / 2, n_fft // 2 + 1)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float64)
    for i in range(n_mels):
        left, centre, right = edges[i], edges[i + 1], edges[i + 2]
        fb[i] = np.maximum(
            0.0,
            np.minimum(
                (freqs - left) / max(centre - left, 1e-9),
                (right - freqs) / max(right - centre, 1e-9),
            ),
        )
    _MEL = (key, fb)
    return fb


def _embed(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """Mean log-mel of the speech frames, centred and unit length. Cheap stand-in for a speaker embedding."""
    n, hop, n_fft = int(0.025 * sr), int(0.010 * sr), 512
    fb = _mel_bank(sr, n_fft, 24)
    specs = []
    window = np.hanning(n)
    step = max(hop, 1)
    for i in range(0, max(0, x.size - n), step):
        fr = x[i : i + n].astype(np.float64) * window
        if float(np.sqrt(np.mean(fr * fr))) < 0.008:
            continue
        specs.append(np.log(fb @ (np.abs(np.fft.rfft(fr, n_fft)) + 1e-8)))
    if not specs:
        return np.zeros(fb.shape[0], dtype=np.float64)
    vec = np.mean(specs, axis=0)
    vec = vec - vec.mean()
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 1e-9 else vec


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    if a is None or b is None or a.size == 0 or b.size == 0:
        return 1.0
    return float(np.clip(np.dot(a, b), -1.0, 1.0))


def _prototype(reader: WavReader, regions: list[tuple[float, float]]) -> np.ndarray | None:
    """The speaker's usual voice: median embedding of clean chunks, with outliers (a second voice) left out."""
    chunks: list[tuple[float, float]] = []
    for a, b in regions:
        t = a
        while t + 1.6 <= b and len(chunks) < 64:
            chunks.append((t, min(b, t + 2.2)))
            t += 2.6
    embs = []
    for a, b in _spread(chunks, 36):
        x = reader.read(a, b)
        if x.size < SR:
            continue
        m = metrics(x)
        if not usable(m):
            continue
        embs.append(_embed(x))
    if not embs:
        return None
    arr = np.stack(embs)
    med = np.median(arr, axis=0)
    norm = float(np.linalg.norm(med))
    if norm < 1e-9:
        return None
    med = med / norm
    if len(embs) >= 4:
        sims = arr @ med
        kept = arr[sims >= float(np.median(sims) - 0.12)]
        if len(kept) >= 2:
            med = np.median(kept, axis=0)
            norm = float(np.linalg.norm(med))
            med = med / norm if norm > 1e-9 else med
    return med


def _rank_value(cand: Candidate, similarity: float) -> float:
    dur = cand.duration
    # The realistic references were 9.6 s, 11.8 s and 12.6 s of one continuous utterance.
    if dur < 8.0:
        bonus = 2.0 * max(0.0, dur - MIN_WINDOW) / 2.0
    elif dur <= 13.5:
        bonus = 5.0
    else:
        bonus = 3.0
    if cand.joined:
        bonus -= 8.0
    return score(cand.metrics) + 120.0 * similarity + bonus


def rank_speaker(
    rows: list[dict], speaker: str, reader: WavReader
) -> tuple[list[Candidate], float]:
    """The best reference for this speaker, and how many seconds they are labelled as speaking.

    One clip. A joined clip (clean lines stuck together) is only used when nothing continuous is usable.
    """
    spans = _spans(rows, speaker)
    speech = sum(b - a for a, b in spans)
    if speech < MIN_SPEECH:
        return [], speech
    others = _others(rows, speaker)
    regions = _regions(spans, others)
    prototype = _prototype(reader, regions)
    scored: list[tuple[Candidate, float]] = []
    for a0, b0 in candidate_spans(rows, speaker):
        raw = reader.read(a0, b0)
        i0, i1 = _trim_bounds(raw)
        if i1 - i0 < int(MIN_WINDOW * SR):
            continue
        a = a0 + i0 / SR
        b = a0 + i1 / SR
        if b - a > MAX_WINDOW:
            b = a + MAX_WINDOW
        x = raw[i0:i1] if abs((b - a) - (i1 - i0) / SR) < 0.05 else reader.read(a, b)
        m = metrics(x)
        if not usable(m):
            continue
        sim = _cosine(_embed(x), prototype) if prototype is not None else 1.0
        m = dict(m, similarity=round(sim, 3))
        cand = Candidate([(a, b)], metrics=m)
        scored.append((cand, sim))
    if prototype is not None and scored:
        best_sim = max(sim for _, sim in scored)
        if best_sim >= 0.85:
            close = [(c, s) for c, s in scored if s >= 0.45]
            if close:
                scored = close
    if not scored:
        joined = _join(reader, regions)
        return ([joined], speech) if joined else ([], speech)
    scored.sort(key=lambda item: _rank_value(item[0], item[1]), reverse=True)
    best = scored[0][0]
    best.score = _rank_value(best, float(best.metrics.get("similarity", 1.0)))
    return [best], speech


def _join(reader: WavReader, regions: list[tuple[float, float]]) -> Candidate | None:
    """Last resort: the cleanest short stretches, stuck together, when the speaker never talks for 6 s straight."""
    pieces_scored = []
    for a, b in regions:
        if b - a < 1.2 or b - a >= MIN_WINDOW:
            continue
        x = reader.read(a, b)
        m = metrics(x) if x.size >= int(0.8 * SR) else None
        if m and usable(m):
            pieces_scored.append((score(m), a, b))
    pieces_scored.sort(reverse=True)
    pieces, total = [], 0.0
    for _, a, b in pieces_scored:
        if total >= 12.0:
            break
        take = min(b - a, MAX_WINDOW - total)
        if take < 0.8:
            continue
        pieces.append((a, a + take))
        total += take
    if total < MIN_SPEECH:
        return None
    pieces.sort()
    x = np.concatenate([reader.read(a, b) for a, b in pieces])
    cand = Candidate(pieces, metrics=metrics(x), joined=True)
    cand.metrics["similarity"] = 1.0
    cand.score = _rank_value(cand, 1.0)
    return cand


def speaker_key(name: str) -> str:
    return "s" + hashlib.sha1((name or "Speaker").encode("utf-8")).hexdigest()[:10]


def stock_voice(name: str, taken: set[int]) -> int:
    """1..STOCK_VOICES from the speaker name, so one speaker keeps one stock voice."""
    first = (
        int(hashlib.sha1((name or "Speaker").encode("utf-8")).hexdigest()[:8], 16) % STOCK_VOICES
    )
    for step in range(STOCK_VOICES):
        pick = (first + step) % STOCK_VOICES + 1
        if pick not in taken:
            return pick
    return first + 1


def _measure(inputs: list[str], head: str) -> dict | None:
    probe = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            *inputs,
            "-filter_complex",
            f"{head}aresample={OUT_SR},loudnorm=I={TARGET_LUFS}:TP=-2:LRA=11:print_format=json[out]",
            "-map",
            "[out]",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    found = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", probe.stderr, re.S)
    if not found:
        return None
    try:
        measured = json.loads(found[-1])
    except ValueError:
        return None
    if str(measured.get("input_i")) in {"-inf", "inf", "nan"}:
        return None
    return measured


def render(audio: Path, pieces: list[tuple[float, float]], dest: Path) -> float:
    """Cut the pieces from the lecture audio, join them, normalise to -20 LUFS (two-pass), short fades.

    Writes 48 kHz mono 16-bit wav ; returns its length in seconds."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    inputs: list[str] = []
    for a, b in pieces:
        inputs += ["-ss", f"{a:.3f}", "-t", f"{max(0.05, b - a):.3f}", "-i", str(audio)]
    labels = "".join(f"[{k}:a]" for k in range(len(pieces)))
    head = f"{labels}concat=n={len(pieces)}:v=0:a=1," if len(pieces) > 1 else labels
    total = sum(b - a for a, b in pieces)
    measured = _measure(inputs, head)
    if measured:
        norm = (
            f"loudnorm=I={TARGET_LUFS}:TP=-2:LRA=11:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
            f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
            f"offset={measured['target_offset']}:linear=true"
        )
    else:
        norm = f"loudnorm=I={TARGET_LUFS}:TP=-2:LRA=11"
    fade = f"afade=t=in:d=0.03,afade=t=out:st={max(0.0, total - 0.05):.3f}:d=0.05"
    tmp = dest.with_name(dest.stem + ".part.wav")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            *inputs,
            "-filter_complex",
            f"{head}aresample={OUT_SR},{norm},aresample={OUT_SR},{fade}[out]",
            "-map",
            "[out]",
            "-ac",
            "1",
            "-ar",
            str(OUT_SR),
            "-c:a",
            "pcm_s16le",
            str(tmp),
        ],
        check=True,
        capture_output=True,
    )
    tmp.replace(dest)
    with wave.open(str(dest), "rb") as handle:
        return handle.getnframes() / float(handle.getframerate())
