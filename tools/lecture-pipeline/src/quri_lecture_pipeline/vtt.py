"""WebVTT parser and <= 15s window splitter ported from Booth's ASR pipeline."""

from __future__ import annotations

import re
from dataclasses import dataclass

_TIMESTAMP_RE = re.compile(
    r"(?:(?P<h>\d+):)?(?P<m>\d{2}):(?P<s>\d{2})[.,](?P<ms>\d{3})"
    r"\s*-->\s*"
    r"(?:(?P<eh>\d+):)?(?P<em>\d{2}):(?P<es>\d{2})[.,](?P<ems>\d{3})"
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？.!?])\s*")


@dataclass(frozen=True)
class TimedCue:
    """A single timed utterance cue with speaker attribution."""

    start: float
    end: float
    speaker: str
    text: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def _to_seconds(h: str | None, m: str, s: str, ms: str) -> float:
    hours = int(h) if h else 0
    return hours * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_vtt(vtt_text: str, *, default_speaker: str = "Speaker") -> list[TimedCue]:
    """Parse WebVTT text (including Zoom speaker prefixes) into TimedCue items."""
    cues: list[TimedCue] = []
    blocks = re.split(r"\r?\n\r?\n", vtt_text.strip())
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines or lines[0].upper().startswith("WEBVTT"):
            continue
        ts_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if ts_idx is None:
            continue
        match = _TIMESTAMP_RE.search(lines[ts_idx])
        if not match:
            continue
        start = _to_seconds(match.group("h"), match.group("m"), match.group("s"), match.group("ms"))
        end = _to_seconds(
            match.group("eh"), match.group("em"), match.group("es"), match.group("ems")
        )
        raw_text = " ".join(lines[ts_idx + 1 :]).strip()
        if not raw_text:
            continue
        speaker = default_speaker
        text = raw_text
        if ":" in raw_text:
            maybe_speaker, rest = raw_text.split(":", 1)
            if 0 < len(maybe_speaker.strip()) <= 40 and rest.strip():
                speaker = maybe_speaker.strip()
                text = rest.strip()
        cues.append(TimedCue(start=round(start, 3), end=round(end, 3), speaker=speaker, text=text))
    return cues


def split_long_cues(
    cues: list[TimedCue],
    *,
    max_window_sec: float = 15.0,
) -> list[TimedCue]:
    """Split cues exceeding max_window_sec into <= 15s sub-cues for tight slide/dub sync."""
    result: list[TimedCue] = []
    for cue in cues:
        if cue.duration <= max_window_sec or not cue.text.strip():
            result.append(cue)
            continue

        parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(cue.text) if p.strip()]
        num_chunks = max(2, int((cue.duration + max_window_sec - 1e-6) // max_window_sec) + 1)
        if len(parts) < num_chunks:
            words = cue.text.split()
            if len(words) >= num_chunks:
                step = max(1, (len(words) + num_chunks - 1) // num_chunks)
                parts = [" ".join(words[i : i + step]) for i in range(0, len(words), step)]
            else:
                step = max(1, (len(cue.text) + num_chunks - 1) // num_chunks)
                parts = [cue.text[i : i + step] for i in range(0, len(cue.text), step)]

        # Group sentence parts into num_chunks balanced buckets
        buckets: list[str] = []
        if len(parts) > num_chunks:
            per = (len(parts) + num_chunks - 1) // num_chunks
            for i in range(0, len(parts), per):
                buckets.append(" ".join(parts[i : i + per]))
        else:
            buckets = parts

        total_chars = sum(max(1, len(b)) for b in buckets)
        cursor = cue.start
        for idx, bucket in enumerate(buckets):
            share = max(1, len(bucket)) / total_chars
            seg_end = (
                cue.end if idx == len(buckets) - 1 else round(cursor + cue.duration * share, 3)
            )
            result.append(
                TimedCue(
                    start=round(cursor, 3),
                    end=seg_end,
                    speaker=cue.speaker,
                    text=bucket.strip(),
                )
            )
            cursor = seg_end
    return result
