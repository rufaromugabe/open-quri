"""Turn ASR output into dub-sized cues, splitting long windows on ASR word timestamps."""

from __future__ import annotations

from .gpu.asr_engine import normalize_word_tokens, split_window_tokens
from .vtt import TimedCue, split_long_cues


def cues_from_asr(result: dict, *, max_window_sec: float = 15.0) -> list[TimedCue]:
    language = str(result.get("language") or "ja")
    words = normalize_word_tokens(result.get("words"))
    rows = sorted(result.get("segments") or [], key=lambda r: (float(r["start"]), float(r["end"])))
    cues: list[TimedCue] = []
    cursor = 0
    for row in rows:
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        cue = TimedCue(
            start=round(float(row["start"]), 3),
            end=round(float(row["end"]), 3),
            speaker=str(row.get("speaker") or "Speaker 1"),
            text=text,
        )
        if cue.duration <= max_window_sec:
            cues.append(cue)
            continue
        while cursor < len(words) and words[cursor]["start"] < cue.start - 1e-3:
            cursor += 1
        inside = []
        k = cursor
        while k < len(words) and words[k]["start"] < cue.end:
            inside.append(words[k])
            k += 1
        pieces: list[dict] = []
        if len(inside) > 1:
            pieces = split_window_tokens(
                inside,
                cue.start,
                cue.end,
                cue.speaker,
                language=language,
                min_seconds=min(6.0, max_window_sec * 0.4),
                target_seconds=min(10.0, max_window_sec * 2 / 3),
                max_seconds=min(12.0, max_window_sec * 0.8),
                soft_cap=max_window_sec,
            )
        if len(pieces) > 1:
            cues.extend(
                split_long_cues(
                    [
                        TimedCue(round(p["start"], 3), round(p["end"], 3), cue.speaker, p["text"])
                        for p in pieces
                    ],
                    max_window_sec=max_window_sec,
                )
            )
        else:
            cues.extend(split_long_cues([cue], max_window_sec=max_window_sec))
    return cues
