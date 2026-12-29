"""Place voiced lines on the lecture clock with natural pacing.

* A line starts at its source start, or after a short breath if the previous line is still
  close. A line that is behind schedule abuts with a short crossfade. Nothing is cut.
* Each line may borrow the silence after it, up to the next line's start.
* A take slightly shorter than its window may slow down to MIN_TEMPO; a take longer than the
  room it has is sped up, at most MAX_SPEEDUP.
* A line that finishes well inside its window is gently centred in the spare slack.
* Loudness follows the source speaker's relative level.
* No source-language audio is mixed under the dub; gaps stay silent.

Writes 48 kHz mono s16le PCM through a memory-mapped file.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import numpy as np

from .voice_refs import WavReader

SR = 48_000
BREATH_SAME = 0.20
BREATH_CHANGE = 0.28
TIGHT_GAP = 0.03
TIGHT_OVERLAP = 0.025
CENTER_FRACTION = 0.40
CENTER_CAP = 1.2
CENTER_MIN_SLACK = 0.12


MAX_SPEEDUP = 1.15
MIN_TEMPO = 0.93
SLOWDOWN_MIN_RATIO = 0.70
SLOWDOWN_MAX_RATIO = 0.95
SHORT_WINDOW_SECONDS = 0.70
SLOT_EXTEND_MAX = 6.0


def effective_slots(
    rows: list[dict], duration: float | None = None, extend_max: float = SLOT_EXTEND_MAX
) -> list[float]:
    """Seconds each line may use: its own span plus the following silence, never into the next."""
    slots: list[float] = []
    for index, row in enumerate(rows):
        start, end = float(row["start"]), float(row["end"])
        if index + 1 < len(rows):
            limit = float(rows[index + 1]["start"])
        else:
            limit = float(duration) if duration else end + extend_max
        reach = min(limit, end + extend_max)
        slots.append(max(0.2, max(end, reach) - start))
    return slots


def gentle_tempo(
    natural: float,
    window: float,
    *,
    min_tempo: float = MIN_TEMPO,
    max_speedup: float = MAX_SPEEDUP,
    avail: float | None = None,
) -> float:
    """Two-way tempo: gentle slowdown or capped speedup."""
    if natural <= 0:
        return 1.0
    room = window if avail is None else avail
    if room > 0.3 and natural > room + 0.02:
        return round(min(max_speedup, max(1.0, natural / room)), 4)
    if window < SHORT_WINDOW_SECONDS:
        return 1.0
    ratio = natural / window
    if ratio < SLOWDOWN_MIN_RATIO or ratio > SLOWDOWN_MAX_RATIO:
        return 1.0
    return round(max(min_tempo, min(1.0, ratio)), 4)


def decode(path: Path, tempo: float = 1.0) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
    if abs(tempo - 1.0) > 0.001:
        cmd += ["-af", f"atempo={tempo:.4f}"]
    cmd += ["-ar", str(SR), "-ac", "1", "-f", "f32le", "-"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.float32).copy()


def frame_db(x: np.ndarray, win: float = 0.02, sr: int = SR) -> np.ndarray:
    n = int(win * sr)
    m = max(1, x.size // n)
    if x.size < n:
        return np.array([-120.0])
    return 10 * np.log10((x[: m * n].reshape(m, n) ** 2).mean(axis=1) + 1e-12)


def active_db(x: np.ndarray, sr: int = SR) -> float:
    """Average level (dBFS) of the speech frames: frames within 25 dB of the loud ones."""
    if x.size < int(0.05 * sr):
        return -90.0
    db = frame_db(x, sr=sr)
    sel = db[db > np.percentile(db, 90) - 25]
    return float(10 * np.log10(np.mean(10 ** (sel / 10))))


def breath_seconds(prev_speaker, speaker) -> float:
    """Natural gap between consecutive dubbed lines when there is slack."""
    if prev_speaker and speaker and prev_speaker != speaker:
        return BREATH_CHANGE
    return BREATH_SAME


def place_line(
    start: float,
    cursor: float,
    *,
    prev_speaker=None,
    speaker=None,
    next_start: float | None = None,
    max_slot: float = 0.0,
) -> tuple[float, bool]:
    """Return (pos, abut) for one voiced line.

    Behind schedule (cursor already past start): tight abutment / short crossfade.
    Otherwise keep a natural breath when consecutive lines are close and the next
    line still has slack before its deadline.
    """
    if cursor <= 0:
        return start, False
    behind = cursor > start
    if behind:
        return max(0.0, cursor - TIGHT_OVERLAP), True
    breath = breath_seconds(prev_speaker, speaker)
    earliest = cursor + breath
    if earliest <= start:
        return start, False
    deadline = next_start if next_start is not None else start + max(max_slot, 0.2)
    if earliest < deadline:
        return earliest, False
    return max(start, cursor + TIGHT_GAP), False


def center_in_window(
    pos: float,
    heard: float,
    start: float,
    end: float,
    *,
    next_start: float | None = None,
    breath: float = BREATH_SAME,
    fraction: float = CENTER_FRACTION,
    cap: float = CENTER_CAP,
    behind: bool = False,
) -> float:
    """Shift a short line forward into spare slack, without missing visual cues.

    The shift is at most `fraction` of the spare tail slack and at most `cap`
    seconds. Behind-schedule lines stay where the abutment placed them.
    """
    if behind or heard <= 0:
        return pos
    window = max(0.05, end - start)
    if heard >= 0.95 * window:
        return pos
    finish = pos + heard
    slack = end - finish
    if next_start is not None:
        slack = min(slack, next_start - breath - finish)
    if slack <= CENTER_MIN_SLACK:
        return pos
    shift = min(cap, max(0.0, fraction) * slack)
    return pos + shift


def stitch(
    lines: list[dict],
    take_for,
    source_wav: Path,
    duration: float,
    dest_pcm: Path,
    *,
    target_db: float = -20.0,
    emphasis: float = 1.0,
    max_speedup: float = 1.15,
    min_tempo: float = 0.93,
    center_fraction: float = CENTER_FRACTION,
    center_cap: float = CENTER_CAP,
) -> list[dict]:
    """lines: dicts with idx, start, max_slot (seconds from start the line may use), in time order.
    take_for(idx) -> Path of the voiced line or None (skipped). Returns one placement dict per line."""
    reader = WavReader(source_wav)
    ja_db = {}
    for ln in lines:
        x = reader.read(
            float(ln["start"]), float(ln.get("end") or ln["start"] + ln["max_slot"]), rate=16_000
        )
        ja_db[ln["idx"]] = active_db(x, sr=16_000)
    voiced = [v for v in ja_db.values() if v > -80]
    ja_med = float(np.median(voiced)) if voiced else target_db

    total = int((duration + 8) * SR)
    dest_pcm.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest_pcm.with_name(dest_pcm.name + ".part")
    with tmp.open("wb") as handle:
        handle.truncate(total * 2)
    timeline = np.memmap(tmp, dtype=np.int16, mode="r+", shape=(total,))
    cursor = 0.0
    prev_speaker = None
    placed: list[dict] = []
    for n, ln in enumerate(lines):
        path = take_for(ln["idx"])
        start = float(ln["start"])
        end = float(ln.get("end") or start + float(ln.get("max_slot") or 0.2))
        window = max(0.05, end - start)
        speaker = ln.get("speaker")
        next_start = float(lines[n + 1]["start"]) if n + 1 < len(lines) else None
        if path is None or not Path(path).exists():
            placed.append(
                {
                    "idx": ln["idx"],
                    "start": start,
                    "pos": start,
                    "drift": 0.0,
                    "tts": 0.0,
                    "heard": 0.0,
                    "atempo": 1.0,
                    "gain_db": 0.0,
                    "skipped": True,
                }
            )
            continue
        pos, abut = place_line(
            start,
            cursor,
            prev_speaker=prev_speaker,
            speaker=speaker,
            next_start=next_start,
            max_slot=float(ln["max_slot"]),
        )
        behind = cursor > start and cursor > 0
        x = decode(Path(path))
        natural = x.size / SR
        avail = start + float(ln["max_slot"]) - pos
        tempo = gentle_tempo(
            natural,
            window,
            min_tempo=min_tempo,
            max_speedup=max_speedup,
            avail=avail,
        )
        if abs(tempo - 1.0) > 0.001:
            x = decode(Path(path), tempo)
        heard = x.size / SR
        breath = breath_seconds(prev_speaker, speaker)
        pos = center_in_window(
            pos,
            heard,
            start,
            end,
            next_start=next_start,
            breath=breath,
            fraction=center_fraction,
            cap=center_cap,
            behind=behind,
        )
        gain_db = 0.0
        if ja_db[ln["idx"]] > -80 and x.size:
            rel = float(np.clip(ja_db[ln["idx"]] - ja_med, -6, 6)) * emphasis
            gain_db = float(np.clip((target_db + rel) - active_db(x), -18, 18))
            x = x * (10 ** (gain_db / 20))
        if x.size:
            fi, fo = (int(0.04 * SR), int(0.04 * SR)) if abut else (int(0.015 * SR), int(0.03 * SR))
            fi, fo = min(fi, x.size), min(fo, x.size)
            x[:fi] *= np.linspace(0, 1, fi) ** 0.5
            x[x.size - fo :] *= np.linspace(1, 0, fo) ** 0.5
            a = int(pos * SR)
            b = min(total, a + x.size)
            if b > a:
                mixed = timeline[a:b].astype(np.float32) / 32768.0 + x[: b - a]
                timeline[a:b] = (np.clip(mixed, -1.0, 32767 / 32768) * 32768.0).astype(np.int16)
        cursor = pos + heard
        prev_speaker = speaker if speaker is not None else prev_speaker
        placed.append(
            {
                "idx": ln["idx"],
                "start": start,
                "pos": round(pos, 3),
                "drift": round(pos - start, 3),
                "tts": round(natural, 3),
                "heard": round(heard, 3),
                "atempo": round(tempo, 4),
                "gain_db": round(gain_db, 2),
                "ja_db": round(ja_db[ln["idx"]], 2),
                "skipped": False,
            }
        )
    timeline.flush()
    del timeline
    # Trim the spare tail to the lecture length.
    with tmp.open("r+b") as handle:
        handle.truncate(max(1, int(duration * SR)) * 2)
    os.replace(tmp, dest_pcm)
    return placed
