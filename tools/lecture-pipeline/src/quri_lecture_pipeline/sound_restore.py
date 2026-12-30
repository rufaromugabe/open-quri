"""Restore meaningful original sounds that contain no speech in every dub.

Dubs are silent between the dubbed lines. When the original recording has a real sound in
such a gap (music, a jingle, a sound from a video or demo, applause), the dub loses it.
This module finds those sounds and puts the original audio back at the same time.

* Speech is found with Silero VAD (and the transcript lines), padded at both edges, so a
  candidate is only taken from audio where nobody speaks. Voices are never separated from
  mixed audio: anything with speech in it is left out.
* A candidate must be clearly louder than the recording's own noise floor and long enough.
* Each candidate is labelled with YAMNet (AudioSet classes). Only clear music, jingles,
  sound effects, applause and similar sounds are kept. Typing, clicks, coughs, breathing,
  laughter, hum, static, room noise, notification sounds, singing or any voice, and
  anything uncertain are rejected.
* In the dub the sound only plays where the dubbed voice is silent too. If a dubbed line
  runs into it, the sound is trimmed and faded, never mixed over the voice.

Both models run on CPU with ONNX Runtime, an optional dependency
(`uv sync --extra sounds`). The weights are downloaded on first use into the user cache
and checked by SHA-256; they are not stored in the repository. Without ONNX Runtime or the
weights the step is skipped with a printed notice.
"""

from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SR = 48_000
DET_SR = 16_000
HOP = 512  # Silero window at 16 kHz: 32 ms
FRAME = HOP / DET_SR

VAD_SPEECH = 0.30
VAD_PAD = 0.35
TRANSCRIPT_PAD = 0.15
LOUD_MARGIN_DB = 10.0
MERGE_GAP = 0.30
MIN_SOUND = 1.0
CONTEXT = 0.5
MIN_KEEP_SCORE = 0.30
MAX_VOICE_SCORE = 0.20
KEEP_OVER_REJECT = 1.5

FADE = 0.04
DUB_GUARD = 0.06
MIN_PIECE = 0.40
PEAK_LIMIT = 0.95

MODELS = {
    "silero_vad.onnx": (
        "https://github.com/snakers4/silero-vad/raw/v6.2/src/silero_vad/data/silero_vad.onnx",
        "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3",
    ),
    "yamnet.onnx": (
        "https://huggingface.co/mydubber-org/yamnet-onnx/resolve/"
        "fc1697c7001385c7aead5a7411cf0474a4812a5d/yamnet.onnx",
        "844ee869ca5426d12c6aa1876280c40099487bda74827da1ccbeeaffbe7143dd",
    ),
}

# YAMNet (AudioSet) class indexes.
VOICE = frozenset(
    list(range(35))  # speech, laughter, crying, singing, humming, ...
    + [63, 65]  # chatter, speech babble
    + [213, 249, 250]  # beatboxing, vocal music, a capella
)
KEEP = {
    "applause": frozenset({58, 61, 62}),
    "music": frozenset(list(range(132, 213)) + list(range(214, 249)) + list(range(251, 277))),
    "sound effect": frozenset(
        {67, 106, 277, 280, 281, 282, 292, 420, 426, 430, 452, 453, 492, 498}
    ),
}
# Sounds that are real but unwanted in a dub: human noises, handling, room noise, alerts.
REJECT = frozenset(
    list(range(35, 58))  # whistling, breathing, cough, sneeze, footsteps, hands ...
    + [64, 66]
    + list(range(348, 382))  # doors, typing, keyboard, writing ...
    + list(range(382, 396))  # alarms, telephone, ringtone, siren, buzzer
    + [400, 401, 402, 410, 411]
    + [454, 455, 460, 461]
    + list(range(485, 491))  # clicking, hum
    + [494]
    + list(range(500, 521))  # rooms, noise, static, mains hum
)


class SoundsUnavailable(RuntimeError):
    """The optional sound detector cannot run (missing package, download or model)."""


@dataclass
class Candidate:
    start: float
    end: float
    level_db: float
    floor_db: float
    vad_max: float
    kind: str = ""
    keep_score: float = 0.0
    voice_score: float = 0.0
    reject_score: float = 0.0
    top: list[tuple[str, float]] = field(default_factory=list)
    accepted: bool = False
    reason: str = ""

    @property
    def duration(self) -> float:
        return self.end - self.start


def cache_dir() -> Path:
    base = os.environ.get("QURI_MODEL_CACHE")
    if base:
        return Path(base)
    root = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(root) / "quri-lecture-pipeline" / "models"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def model_path(name: str) -> Path:
    url, digest = MODELS[name]
    folder = cache_dir()
    path = folder / name
    if path.is_file() and _sha256(path) == digest:
        return path
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    try:
        with urllib.request.urlopen(url, timeout=120) as resp, tmp.open("wb") as out:
            while block := resp.read(1 << 20):
                out.write(block)
    except Exception as exc:  # network, DNS, HTTP errors
        tmp.unlink(missing_ok=True)
        raise SoundsUnavailable(f"could not download {name}: {exc}") from exc
    if _sha256(tmp) != digest:
        tmp.unlink(missing_ok=True)
        raise SoundsUnavailable(f"downloaded {name} failed its checksum")
    tmp.replace(path)
    return path


def _session(name: str):
    try:
        import onnxruntime as ort
    except ImportError as exc:
        raise SoundsUnavailable(
            "onnxruntime is not installed (install the optional extra: uv sync --extra sounds)"
        ) from exc
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, min(4, os.cpu_count() or 1))
    try:
        return ort.InferenceSession(
            str(model_path(name)), sess_options=opts, providers=["CPUExecutionProvider"]
        )
    except SoundsUnavailable:
        raise
    except Exception as exc:
        raise SoundsUnavailable(f"could not load {name}: {exc}") from exc


def silero_probs(audio16: np.ndarray, session=None) -> np.ndarray:
    """Speech probability per 32 ms frame from Silero VAD."""
    sess = session or _session("silero_vad.onnx")
    state = np.zeros((2, 1, 128), dtype=np.float32)
    ctx = np.zeros(64, dtype=np.float32)
    sr = np.array(DET_SR, dtype=np.int64)
    out = []
    for i in range(len(audio16) // HOP):
        chunk = audio16[i * HOP : (i + 1) * HOP].astype(np.float32)
        prob, state = sess.run(
            None, {"input": np.concatenate([ctx, chunk])[None], "state": state, "sr": sr}
        )
        ctx = chunk[-64:]
        out.append(float(prob.ravel()[0]))
    return np.array(out, dtype=np.float32)


def frame_db(audio16: np.ndarray, frames: int) -> np.ndarray:
    x = audio16[: frames * HOP].reshape(frames, HOP)
    return 10 * np.log10((x.astype(np.float64) ** 2).mean(axis=1) + 1e-12)


def noise_floor_db(db: np.ndarray) -> float:
    """Quiet background of this recording: 10th percentile of frames that are not digital silence."""
    real = db[db > -100]
    if not len(real):
        return -100.0
    return float(np.percentile(real, 10))


def _dilate(mask: np.ndarray, frames: int) -> np.ndarray:
    if frames <= 0 or not mask.any():
        return mask
    return np.convolve(mask.astype(np.int8), np.ones(2 * frames + 1, dtype=np.int8), "same") > 0


def speech_mask(probs: np.ndarray, lines: list[tuple[float, float]] | None = None) -> np.ndarray:
    mask = _dilate(probs >= VAD_SPEECH, int(round(VAD_PAD / FRAME)))
    for start, end in lines or []:
        a = max(0, int((start - TRANSCRIPT_PAD) / FRAME))
        b = min(len(mask), int(np.ceil((end + TRANSCRIPT_PAD) / FRAME)))
        mask[a:b] = True
    return mask


def find_candidates(
    audio16: np.ndarray, probs: np.ndarray, lines: list[tuple[float, float]] | None = None
) -> tuple[list[Candidate], float]:
    n = min(len(probs), len(audio16) // HOP)
    probs = probs[:n]
    db = frame_db(audio16, n)
    floor = noise_floor_db(db)
    free = ~speech_mask(probs, lines)
    loud = free & (db > floor + LOUD_MARGIN_DB)
    idx = np.flatnonzero(loud)
    events: list[list[int]] = []
    gap = int(round(MERGE_GAP / FRAME))
    for k in idx:
        if events and k - events[-1][1] <= gap and free[events[-1][1] : k].all():
            events[-1][1] = int(k) + 1
        else:
            events.append([int(k), int(k) + 1])
    out = []
    for a, b in events:
        # Grow into the quiet lead-in and tail while nobody speaks.
        s, e = a, b
        limit = int(round(CONTEXT / FRAME))
        while s > 0 and a - s < limit and free[s - 1] and db[s - 1] > floor + 3:
            s -= 1
        while e < n and e - b < limit and free[e] and db[e] > floor + 3:
            e += 1
        cand = Candidate(
            start=round(s * FRAME, 3),
            end=round(e * FRAME, 3),
            level_db=round(float(np.percentile(db[a:b], 90)), 1),
            floor_db=round(floor, 1),
            vad_max=round(float(probs[s:e].max()), 3),
        )
        if cand.duration < MIN_SOUND:
            cand.reason = f"too short ({cand.duration:.2f}s)"
        out.append(cand)
    return out, floor


def classify(
    cand: Candidate, audio16: np.ndarray, session, labels: list[str] | None = None
) -> None:
    a = max(0, int(cand.start * DET_SR))
    b = min(len(audio16), int(cand.end * DET_SR))
    seg = audio16[a:b].astype(np.float32)
    if len(seg) < int(0.96 * DET_SR):
        seg = np.pad(seg, (0, int(0.96 * DET_SR) - len(seg)))
    scores = session.run(None, {"waveform": seg})[0]
    # Loudest frames decide: a short sound inside the clip should not be averaged away.
    top_frames = scores[np.argsort(-scores.max(axis=1))[: max(1, len(scores) // 2 + 1)]]
    sc = top_frames.max(axis=0)
    cand.voice_score = round(float(sc[list(VOICE)].max()), 3)
    keep = {kind: float(sc[list(ids)].max()) for kind, ids in KEEP.items()}
    cand.kind = max(keep, key=keep.get)
    cand.keep_score = round(keep[cand.kind], 3)
    cand.reject_score = round(float(sc[list(REJECT)].max()), 3)
    order = np.argsort(-sc)[:4]
    cand.top = [((labels[i] if labels else str(i)), round(float(sc[i]), 3)) for i in order]
    if cand.reason:
        return
    if cand.voice_score > MAX_VOICE_SCORE:
        cand.reason = "voice"
    elif cand.keep_score < MIN_KEEP_SCORE:
        cand.reason = "no clear meaningful sound"
    elif cand.keep_score < KEEP_OVER_REJECT * cand.reject_score:
        cand.reason = "uncertain or unwanted sound"
    else:
        cand.accepted = True
        cand.reason = "kept"


def detect_sounds(
    audio16: np.ndarray, lines: list[tuple[float, float]] | None = None
) -> tuple[list[Candidate], float]:
    """All candidates with their classification. Raises SoundsUnavailable if models cannot run."""
    vad = _session("silero_vad.onnx")
    yamnet = _session("yamnet.onnx")
    probs = silero_probs(audio16, vad)
    cands, floor = find_candidates(audio16, probs, lines)
    for cand in cands:
        classify(cand, audio16, yamnet)
    return cands, floor


def _fmt(t: float) -> str:
    t = int(round(t))
    return (
        f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"
    )


def describe_sounds(cands: list[Candidate]) -> str:
    kept = [c for c in cands if c.accepted]
    if not kept:
        return f"Original sounds: none restored ({len(cands)} non-speech sounds checked)."
    rows = [f"Original sounds restored in the dubs ({len(kept)}):"]
    rows += [f"  {_fmt(c.start)}-{_fmt(c.end)}  {c.kind} ({c.keep_score:.2f})" for c in kept]
    return "\n".join(rows)


def decode_16k(path: Path) -> np.ndarray:
    """Any media file as mono 16 kHz float audio, decoded with ffmpeg."""
    import subprocess

    res = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(DET_SR),
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
    )
    if res.returncode != 0:
        raise SoundsUnavailable(f"could not decode {Path(path).name}")
    return np.frombuffer(res.stdout, dtype=np.float32)


def detect_in_media(path: Path, lines: list[tuple[float, float]] | None = None) -> list[Candidate]:
    """Accepted and rejected candidates of a recording. Raises SoundsUnavailable."""
    cands, _ = detect_sounds(decode_16k(path), lines)
    return cands


def detect_for_pipeline(path: Path) -> list[tuple[float, float]] | None:
    """Sounds to restore, or None when the optional detector cannot run (prints why)."""
    try:
        cands = detect_in_media(path)
    except SoundsUnavailable as exc:
        notice(str(exc))
        return None
    except Exception as exc:  # never fail a dub because of this optional step
        notice(f"detection failed: {exc}")
        return None
    print(describe_sounds(cands))
    return [(c.start, c.end) for c in cands if c.accepted]


# ---------------------------------------------------------------- mixing into a dub


def _levels(x: np.ndarray, win: float = 0.01) -> np.ndarray:
    n = int(win * SR)
    m = len(x) // n
    if m == 0:
        return np.array([-120.0])
    return 10 * np.log10((x[: m * n].reshape(m, n) ** 2).mean(axis=1) + 1e-12)


def dub_silent_mask(dub: np.ndarray) -> np.ndarray:
    """10 ms frames of the dub that hold no dubbed voice."""
    lv = _levels(dub)
    loud = float(np.percentile(lv, 95))
    quiet = float(np.percentile(lv, 10))
    thr = max(loud - 30.0, quiet + 6.0)
    silent = lv < thr
    # Guard around the voice.
    g = int(round(DUB_GUARD / 0.01))
    return ~_dilate(~silent, g)


def restore_sounds(
    dub: np.ndarray,
    original: np.ndarray,
    sounds: list[tuple[float, float]],
    *,
    gain_db: float = 0.0,
    fade: float = FADE,
) -> tuple[np.ndarray, list[dict]]:
    """Put original audio of each sound into the dub where the dubbed voice is silent.

    dub and original are mono 48 kHz float arrays on the same timeline. Parts of a sound
    where the dubbed voice plays are dropped; pieces shorter than MIN_PIECE are dropped.
    """
    out = dub.copy()
    n = min(len(dub), len(original))
    silent = dub_silent_mask(dub[:n])
    f = max(1, int(fade * SR))
    ramp = np.sin(np.linspace(0.0, np.pi / 2, f, dtype=np.float32)) ** 2
    gain = 10 ** (float(np.clip(gain_db, -12, 12)) / 20)
    report = []
    for start, end in sounds:
        a = max(0, int(start / 0.01))
        b = min(len(silent), int(np.ceil(end / 0.01)))
        pieces = []
        k = a
        while k < b:
            if not silent[k]:
                k += 1
                continue
            j = k
            while j < b and silent[j]:
                j += 1
            pieces.append((k, j))
            k = j
        placed = []
        for p, q in pieces:
            s = max(0, int(p * 0.01 * SR))
            e = min(n, int(q * 0.01 * SR))
            if (e - s) / SR < MIN_PIECE or e - s < 2 * f:
                continue
            src = original[s:e] * gain
            src[:f] *= ramp
            src[-f:] *= ramp[::-1]
            peak = float(np.abs(src).max()) if len(src) else 0.0
            if peak > PEAK_LIMIT:
                src *= PEAK_LIMIT / peak
            out[s:e] = src
            placed.append((round(s / SR, 3), round(e / SR, 3)))
        report.append({"start": start, "end": end, "placed": placed})
    np.clip(out, -1.0, 32767 / 32768, out=out)
    return out, report


def speech_match_gain_db(original: np.ndarray, dub: np.ndarray) -> float:
    """Gain that brings original speech to the level of the dubbed speech."""
    from .pacing import active_db

    o = active_db(original)
    d = active_db(dub)
    if o < -70 or d < -70:
        return 0.0
    return float(d - o)


def notice(message: str) -> None:
    print(f"Original sounds: skipped, {message}", file=sys.stderr)
