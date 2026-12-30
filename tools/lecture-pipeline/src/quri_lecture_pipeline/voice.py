"""Cloned-voice dubbing: automatic speaker references, GPU IndexTTS, paced stitching."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from . import voice_refs
from .cache import digest_of, file_digest, read_json, write_json
from .gpu.tts_engine import TTS_LANGUAGES
from .gpu_client import GpuClient
from .media import mux_dub
from .original_audio import insert_original, plan_spans, read_wav
from .pacing import effective_slots, stitch
from .sound_restore import restore_sounds, speech_match_gain_db
from .speech import spoken_for_voice
from .vtt import TimedCue

TTS_SETTINGS = {
    "emo_alpha": 0.7,
    "min_factor": 0.8,
    "fit_margin": 0.97,
    "max_refine": 2,
    "takes": 1,
    "seed": 1234,
}


def can_voice(locale: str) -> bool:
    return locale in TTS_LANGUAGES


def cue_rows(cues: list[TimedCue]) -> list[dict]:
    return [
        {"idx": i, "start": c.start, "end": c.end, "speaker": c.speaker} for i, c in enumerate(cues)
    ]


def select_references(
    cues: list[TimedCue], turns: list[dict] | None, source_wav: Path, folder: Path
) -> list[dict]:
    """Pick one reference per speaker automatically. Returns speaker specs for the GPU app."""
    rows = cue_rows(cues)
    manifest = folder / "references.json"
    key = digest_of([rows, turns])
    cached = read_json(manifest)
    if (
        isinstance(cached, dict)
        and cached.get("key") == key
        and all((folder / s["file"]).is_file() for s in cached["speakers"] if s.get("file"))
    ):
        return cached["speakers"]
    # Diarization turns show overlaps that the per-line labels hide.
    spans = [dict(t) for t in turns] if turns else rows
    known = {str(s.get("speaker")) for s in spans}
    spans += [r for r in rows if r["speaker"] not in known]
    groups = voice_refs.speaker_rows(rows)
    speech = {
        name: sum(rows[k]["end"] - rows[k]["start"] for k in ks) for name, ks in groups.items()
    }
    reader = voice_refs.WavReader(source_wav)
    taken: set[int] = set()
    speakers: list[dict] = []
    for name in sorted(groups, key=lambda n: -speech[n]):
        key = voice_refs.speaker_key(name)
        candidates, _ = voice_refs.rank_speaker(spans, name, reader)
        if not candidates and spans is not rows:
            candidates, _ = voice_refs.rank_speaker(rows, name, reader)
        if not candidates:
            stock = voice_refs.stock_voice(name, taken)
            taken.add(stock)
            speakers.append({"key": key, "name": name, "source": "stock", "stock_voice": stock})
            print(f"  {name}: not enough clean speech to clone; using stock voice {stock}.")
            continue
        best = candidates[0]
        dest = folder / f"ref-{key}.wav"
        seconds = voice_refs.render(source_wav, best.pieces, dest)
        speakers.append({"key": key, "name": name, "source": "auto", "file": dest.name})
        print(f"  {name}: automatic voice reference {seconds:.1f}s from {best.start:.0f}s.")
    write_json(manifest, {"key": key, "speakers": speakers})
    return speakers


def build_spec(
    cues: list[TimedCue],
    texts: list[str],
    locale: str,
    speakers: list[dict],
    duration: float,
) -> dict:
    rows = cue_rows(cues)
    slots = effective_slots(rows, duration)
    lines = []
    for row, slot, text in zip(rows, slots, texts, strict=True):
        spoken = spoken_for_voice(text, locale)
        if not spoken:
            continue
        lines.append(
            {
                "idx": row["idx"],
                "speaker": voice_refs.speaker_key(row["speaker"]),
                "text": spoken,
                "start": round(row["start"], 3),
                "end": round(row["end"], 3),
                "slot": round(max(0.2, row["end"] - row["start"]), 3),
                "max_slot": round(slot, 3),
            }
        )
    return {
        "version": 1,
        "lang": locale,
        "duration_s": round(duration, 3),
        "speakers": speakers,
        "settings": {**TTS_SETTINGS, "lang": locale},
        "lines": lines,
    }


def dub_locale(
    gpu: GpuClient,
    *,
    locale: str,
    cues: list[TimedCue],
    texts: list[str],
    speakers: list[dict],
    ref_dir: Path,
    video: Path,
    source_wav: Path,
    source_m4a: Path,
    duration: float,
    work: Path,
    dest: Path,
    kept: list[bool] | None = None,
    kept_stretches: list | None = None,
    sounds: list[tuple[float, float]] | None = None,
) -> Path:
    spec = build_spec(cues, texts, locale, speakers, duration)
    if kept:
        # Lines already spoken in English are not voiced; the original audio goes there.
        spec["lines"] = [ln for ln in spec["lines"] if not kept[ln["idx"]]]
    if not spec["lines"]:
        raise RuntimeError(f"No {locale} lines to voice.")
    refs = {s["key"]: ref_dir / s["file"] for s in speakers if s.get("file")}
    key = digest_of([spec, {k: file_digest(p) for k, p in refs.items()}])
    takes = work / f"tts-{locale}-{key}"
    pending_file = takes / "pending.json"
    done_file = takes / "done.json"

    def remember(state: dict | None) -> None:
        if state is None:
            pending_file.unlink(missing_ok=True)
        else:
            write_json(pending_file, state)

    if not read_json(done_file):
        print(f"Voicing {len(spec['lines'])} {locale} lines on the GPU app ...")
        gpu.synthesize(
            spec, source_m4a, refs, takes, pending=read_json(pending_file), remember=remember
        )
        write_json(done_file, {"lines": len(spec["lines"])})
    else:
        print(f"Reusing cached {locale} voice takes.")

    rows = cue_rows(cues)
    slots = effective_slots(rows, duration)
    lines = [{**row, "max_slot": slot} for row, slot in zip(rows, slots, strict=True)]
    pcm = work / f"dub-{locale}.pcm"
    placed = stitch(lines, lambda idx: takes / f"{idx:04d}.wav", source_wav, duration, pcm)
    spans = []
    if kept and kept_stretches:
        dub = np.fromfile(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        original = read_wav(source_wav)
        spans = plan_spans(rows, kept_stretches, placed, original, dub)
        dub, report = insert_original(dub, original, spans)
        (np.clip(dub, -1.0, 32767 / 32768) * 32768.0).astype(np.int16).tofile(pcm)
        write_json(work / f"kept-english-{locale}.json", report)
    if sounds:
        # Original non-speech sounds go back where the dubbed voice is silent too.
        dub = np.fromfile(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        original = read_wav(source_wav)
        if spans:
            # Kept English already plays the original; leave those stretches alone.
            sounds = [
                (a, b) for a, b in sounds if not any(a < k.end and b > k.start for k in spans)
            ]
        dub, sound_report = restore_sounds(
            dub, original, sounds, gain_db=speech_match_gain_db(original, dub)
        )
        (np.clip(dub, -1.0, 32767 / 32768) * 32768.0).astype(np.int16).tofile(pcm)
        write_json(work / f"restored-sounds-{locale}.json", sound_report)
    write_json(work / f"placement-{locale}.json", placed)
    drift = max((p["drift"] for p in placed), default=0.0)
    print(f"  placed {locale} lines (max drift {drift:.1f}s)", file=sys.stderr)
    try:
        return mux_dub(video, pcm, dest, duration)
    finally:
        pcm.unlink(missing_ok=True)
