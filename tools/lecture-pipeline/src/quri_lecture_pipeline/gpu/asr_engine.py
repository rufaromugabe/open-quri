"""Cohere Transcribe ASR and pyannote diarization helpers for the Modal GPU workers.

GPU libraries are imported inside functions so the pure helpers can be unit-tested locally.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

COHERE_MODEL = "CohereLabs/cohere-transcribe-2.0"
DEFAULT_ASR_MODEL = COHERE_MODEL
ASR_LANGUAGES = ("ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh")
UNSPACED_LANGUAGES = ("ja", "zh")
DEFAULT_ASR_WORKERS = 6
DEFAULT_ASR_BATCH = 24
COHERE_LANGUAGE = "ja"
COHERE_TRANSCRIPT_MODE = "verbatim"
# Cohere itself splits audio longer than 35 s, so clips stay under 30 s.
MAX_WINDOW_SECONDS = 30.0
WINDOW_PAD_SECONDS = 0.12
LINE_MIN_SECONDS = 6.0
LINE_TARGET_SECONDS = 10.0
LINE_MAX_SECONDS = 12.0
LINE_SOFT_CAP = 15.0
LINE_PAUSE_SECONDS = 0.55
CUT_PAUSE_SECONDS = 0.35
LINE_MERGE_SECONDS = 2.0
# Relaxed Silero VAD so quiet lecturer speech is kept instead of clipped into silent gaps.
SILERO_VAD_PARAMETERS = {
    "threshold": 0.35,
    "min_silence_duration_ms": 500,
    "speech_pad_ms": 400,
}
PYANNOTE_PIPELINE = "pyannote/speaker-diarization-3.1"
PYANNOTE_REPOS = (
    "https://huggingface.co/pyannote/speaker-diarization-3.1",
    "https://huggingface.co/pyannote/segmentation-3.0",
    "https://huggingface.co/pyannote/wespeaker-voxceleb-resnet34-LM",
)
PYANNOTE_AUTH_REPOS = PYANNOTE_REPOS + (
    "https://huggingface.co/pyannote/speaker-diarization-community-1",
)
DEFAULT_MAX_SPEAKERS = 8
FALLBACK_SPEAKER_LIMIT = 12
LECTURE_SPEAKER_LIMIT = 15
_JA_LINE_END = re.compile(r"[。！？!?]$")
_JA_SENTENCE_END = re.compile(r"[。．.！？!?]$")
_JA_CLAUSE_END = re.compile(r"[、，,]$")
_JA_SENTENCE_MARKS = set("。．.！？!?")
_JA_CLAUSE_MARKS = set("、，,")

_COHERE_PROCESSOR = None
_COHERE_MODEL = None
_SILERO_MODEL = None


class DiarizationError(RuntimeError):
    """Raised when speaker labels would be unsafe to send downstream."""


def assign_speakers(segments: list[dict], turns: list[dict]) -> list[dict]:
    """Label each ASR segment with the diarization turn that overlaps it most."""
    labeled = []
    for segment in segments:
        start = float(segment["start"])
        end = float(segment["end"])
        best_speaker = segment.get("speaker") or "Speaker 1"
        best_overlap = 0.0
        for turn in turns:
            overlap = min(end, float(turn["end"])) - max(start, float(turn["start"]))
            if overlap > best_overlap:
                best_overlap = overlap
                best_speaker = str(turn.get("speaker") or best_speaker)
        row = dict(segment)
        row["speaker"] = best_speaker
        labeled.append(row)
    return labeled


def merge_turns(turns: list[dict], gap: float = 0.35) -> list[dict]:
    """Join neighbouring turns of the same speaker when the pause is short."""
    if not turns:
        return []
    ordered = sorted(turns, key=lambda t: (float(t["start"]), float(t["end"])))
    out = [dict(ordered[0])]
    for turn in ordered[1:]:
        prev = out[-1]
        same = str(prev.get("speaker")) == str(turn.get("speaker"))
        if same and float(turn["start"]) - float(prev["end"]) <= gap:
            prev["end"] = max(float(prev["end"]), float(turn["end"]))
        else:
            out.append(dict(turn))
    return out


def speaker_name(index: int) -> str:
    return f"Speaker {index + 1}"


def max_speakers() -> int:
    raw = (os.environ.get("DIARIZATION_MAX_SPEAKERS") or str(DEFAULT_MAX_SPEAKERS)).strip()
    try:
        value = int(raw)
    except ValueError:
        value = DEFAULT_MAX_SPEAKERS
    return min(FALLBACK_SPEAKER_LIMIT, max(1, value))


def distinct_speakers(rows: list[dict]) -> list[str]:
    return sorted({str(row.get("speaker")) for row in rows if row.get("speaker")})


def guard_speaker_count(speakers: list[str], diarizer: str) -> None:
    count = len({str(name) for name in speakers if name})
    if diarizer == "fallback" and count > FALLBACK_SPEAKER_LIMIT:
        raise DiarizationError(
            f"Fallback diarization produced {count} speakers (limit {FALLBACK_SPEAKER_LIMIT}). "
            "Refusing to emit unbounded speaker IDs."
        )
    if count > LECTURE_SPEAKER_LIMIT:
        raise DiarizationError(
            f"Diarization produced {count} speakers, which is not plausible for a lecture "
            f"(limit {LECTURE_SPEAKER_LIMIT})."
        )


def _hf_token() -> str:
    return (os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN") or "").strip()


def _hf_cache_dir() -> str:
    cache = Path(os.environ.get("HF_HOME") or "/models/hf")
    cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(cache))
    hub = Path(
        os.environ.get("HUGGINGFACE_HUB_CACHE") or os.environ.get("HF_HUB_CACHE") or cache / "hub"
    )
    hub.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(hub))
    os.environ.setdefault("HF_HUB_CACHE", str(hub))
    return str(cache)


def _hf_status_code(exc: BaseException) -> int | None:
    for candidate in (exc, getattr(exc, "response", None)):
        if candidate is None:
            continue
        raw = getattr(candidate, "status_code", None)
        try:
            if raw is not None:
                return int(raw)
        except (TypeError, ValueError):
            continue
    return None


def _is_hf_auth_error(exc: Exception) -> bool:
    """True when Hugging Face rejected the token or a gated pyannote license."""
    if _hf_status_code(exc) in {401, 403}:
        return True
    name = type(exc).__name__.lower()
    if name == "gatedrepoerror":
        return True
    text = f"{name} {exc}".lower()
    needles = (
        "401",
        "403",
        "gated",
        "unauthorized",
        "forbidden",
        "cannot access gated",
        "access to model",
        "is restricted",
        "please log in",
        "invalid credentials",
        "returned no model",
    )
    return any(needle in text for needle in needles)


def _pyannote_failure_message(exc: Exception) -> str:
    message = (
        "pyannote speaker diarization failed while HF_TOKEN is set "
        f"({type(exc).__name__}: {exc}). "
        "The pipeline will not fall back to pause-splitting or unbounded speaker IDs."
    )
    if not _is_hf_auth_error(exc):
        return message
    repos = ", ".join(PYANNOTE_AUTH_REPOS)
    return (
        f"{message} "
        "Accept the gated model licenses for the Hugging Face account that owns HF_TOKEN, then retry: "
        f"{repos}."
    )


def _annotation_from_pyannote_result(result):
    """Return a pyannote Annotation from either 3.x or 4.x pipeline output.

    pyannote.audio 3.x returns an Annotation with ``itertracks``. 4.x returns a
    ``DiarizeOutput`` whose Annotation lives on ``speaker_diarization``.
    """
    annotation = getattr(result, "speaker_diarization", None)
    if annotation is not None and hasattr(annotation, "itertracks"):
        return annotation
    if hasattr(result, "itertracks"):
        return result
    raise DiarizationError(
        "pyannote returned an unrecognized diarization result "
        f"({type(result).__name__}). Expected an Annotation or DiarizeOutput."
    )


def _load_pyannote_pipeline(token: str):
    from pyannote.audio import Pipeline

    cache = _hf_cache_dir()
    attempts = (
        {"use_auth_token": token, "cache_dir": cache},
        {"token": token, "cache_dir": cache},
        {"use_auth_token": token},
        {"token": token},
    )
    last_type_error: TypeError | None = None
    for kwargs in attempts:
        try:
            pipeline = Pipeline.from_pretrained(PYANNOTE_PIPELINE, **kwargs)
        except TypeError as exc:
            last_type_error = exc
            continue
        if pipeline is None:
            raise DiarizationError(
                _pyannote_failure_message(
                    RuntimeError("Pipeline.from_pretrained returned no model")
                )
            )
        return pipeline
    raise DiarizationError(
        _pyannote_failure_message(
            last_type_error or TypeError("unsupported pyannote auth arguments")
        )
    )


def diarize_pyannote(wav: Path, token: str) -> list[dict]:
    pipeline = _load_pyannote_pipeline(token)
    try:
        import torch

        if torch.cuda.is_available():
            pipeline.to(torch.device("cuda"))
    except Exception:
        pass
    bounds = {"min_speakers": 1, "max_speakers": max_speakers()}
    try:
        result = pipeline(str(wav), **bounds)
    except TypeError:
        result = pipeline(str(wav))
    annotation = _annotation_from_pyannote_result(result)
    turns = []
    mapping: dict[str, str] = {}
    for turn, _, speaker in annotation.itertracks(yield_label=True):
        if speaker not in mapping:
            mapping[speaker] = speaker_name(len(mapping))
        turns.append(
            {"start": float(turn.start), "end": float(turn.end), "speaker": mapping[speaker]}
        )
    merged = merge_turns(turns)
    guard_speaker_count(distinct_speakers(merged), "pyannote")
    return merged


def _read_mono(wav: Path, sr: int = 16000):
    import subprocess

    import numpy as np

    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(wav), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32).copy(), sr


def diarize_required(wav: Path) -> tuple[list[dict], str]:
    """Pyannote diarization for the no-VTT path. Never pause-splits on failure."""
    token = _hf_token()
    if not token:
        raise DiarizationError(
            "pyannote speaker diarization needs HF_TOKEN. "
            "The pipeline will not fall back to pause-splitting or unbounded speaker IDs. "
            "Accept the gated model licenses, then retry: " + ", ".join(PYANNOTE_AUTH_REPOS) + "."
        )
    try:
        turns = diarize_pyannote(wav, token)
    except DiarizationError:
        raise
    except Exception as exc:
        raise DiarizationError(_pyannote_failure_message(exc)) from exc
    guard_speaker_count(distinct_speakers(turns), "pyannote")
    return turns, "pyannote"


def pauses_from_speech(
    speech: list[dict],
    start: float,
    end: float,
    min_pause: float = 0.25,
) -> list[tuple[float, float]]:
    """Internal silence gaps inside [start, end] from VAD speech regions."""
    regions = []
    for row in speech or []:
        region_start = max(start, float(row["start"]))
        region_end = min(end, float(row["end"]))
        if region_end > region_start:
            regions.append((region_start, region_end))
    regions.sort()
    pauses = []
    cursor = start
    for region_start, region_end in regions:
        if region_start - cursor >= min_pause:
            pauses.append((cursor, region_start))
        cursor = max(cursor, region_end)
    if end - cursor >= min_pause:
        pauses.append((cursor, end))
    return pauses


def split_long_window(
    start: float,
    end: float,
    pauses: list[tuple[float, float]] | None = None,
    max_seconds: float = MAX_WINDOW_SECONDS,
) -> list[tuple[float, float]]:
    """Split a window longer than max_seconds at internal pauses.

    Cuts land on pause midpoints. If a stretch has no usable pause, it is hard-split
    at max_seconds so Cohere never sees an oversized clip.
    """
    start = float(start)
    end = float(end)
    if end <= start:
        return []
    if end - start <= max_seconds + 1e-6:
        return [(start, end)]
    cuts = []
    for pause_start, pause_end in pauses or []:
        mid = (float(pause_start) + float(pause_end)) / 2.0
        if start + 0.2 < mid < end - 0.2:
            cuts.append(mid)
    cuts = sorted(set(cuts))
    pieces: list[tuple[float, float]] = []
    cursor = start
    while end - cursor > max_seconds + 1e-6:
        limit = cursor + max_seconds
        candidates = [cut for cut in cuts if cursor + 0.4 < cut <= limit]
        nxt = candidates[-1] if candidates else limit
        pieces.append((cursor, nxt))
        cursor = nxt
    if end - cursor > 0.05:
        pieces.append((cursor, end))
    return pieces or [(start, end)]


def _word_text(row: dict) -> str:
    return str(row.get("text") or row.get("word") or "").strip()


def normalize_word_tokens(words: list[dict] | None) -> list[dict]:
    """Turn Cohere timestamp rows into sorted {text, start, end} tokens."""
    tokens = []
    for row in words or []:
        text = _word_text(row)
        if not text:
            continue
        stamp = row.get("timestamp") or row.get("timestamps")
        if isinstance(stamp, (list, tuple)) and len(stamp) >= 2:
            start, end = float(stamp[0]), float(stamp[1])
        else:
            start = float(row.get("start") or 0.0)
            end = float(row.get("end") or start)
        tokens.append({"text": text, "start": start, "end": max(end, start)})
    tokens.sort(key=lambda row: (row["start"], row["end"]))
    return tokens


def shift_word_timestamps(
    words: list[dict] | None,
    offset: float,
    *,
    clamp_start: float | None = None,
    clamp_end: float | None = None,
) -> list[dict]:
    """Move clip-relative Cohere timestamps onto the lecture clock."""
    shifted = []
    for stamp in words or []:
        item = dict(stamp)
        raw = item.get("timestamp") or item.get("timestamps")
        if isinstance(raw, (list, tuple)) and len(raw) >= 2:
            start = float(raw[0]) + offset
            end = float(raw[1]) + offset
        else:
            start = float(item.get("start") or 0.0) + offset
            end = float(item.get("end") or start) + offset
        if clamp_start is not None:
            start = max(float(clamp_start), start)
            end = max(start, end)
        if clamp_end is not None:
            end = min(float(clamp_end), end)
            start = min(start, end)
        item["timestamp"] = (start, end)
        item["start"] = start
        item["end"] = end
        shifted.append(item)
    return shifted


def _token_closes_sentence(tokens: list[dict], index: int) -> bool:
    text = tokens[index]["text"]
    if _JA_SENTENCE_END.search(text) or (text and text[-1] in _JA_SENTENCE_MARKS):
        return True
    if index + 1 < len(tokens) and tokens[index + 1]["text"] in _JA_SENTENCE_MARKS:
        return True
    return False


def _token_closes_clause(tokens: list[dict], index: int) -> bool:
    text = tokens[index]["text"]
    if _JA_CLAUSE_END.search(text) or (text and text[-1] in _JA_CLAUSE_MARKS):
        return True
    if index + 1 < len(tokens) and tokens[index + 1]["text"] in _JA_CLAUSE_MARKS:
        return True
    return False


def join_tokens(parts: list[str], language: str = COHERE_LANGUAGE) -> str:
    """Join ASR tokens; spaced languages get a space between words."""
    if language in UNSPACED_LANGUAGES:
        return "".join(parts).strip()
    out = ""
    for part in parts:
        if out and part and part[0] not in (_JA_SENTENCE_MARKS | _JA_CLAUSE_MARKS | {"'", "-"}):
            out += " "
        out += part
    return out.strip()


def _line_from_tokens(
    tokens: list[dict], speaker: str | None, language: str = COHERE_LANGUAGE
) -> dict | None:
    if not tokens:
        return None
    text = join_tokens([item["text"] for item in tokens], language)
    if not text:
        return None
    return {
        "start": tokens[0]["start"],
        "end": max(tokens[-1]["end"], tokens[0]["start"] + 0.2),
        "text": text,
        "speaker": speaker,
    }


def _choose_cut(
    tokens: list[dict],
    start_idx: int,
    *,
    min_seconds: float,
    target_seconds: float,
    max_seconds: float,
    soft_cap: float,
    pause_seconds: float,
) -> int:
    """Pick the inclusive end index of the next sub-segment starting at start_idx.

    Prefer a sentence end near the target duration, then the largest inter-word
    pause, then clause punctuation. Hard-cut at the soft cap when speech never
    breaks.
    """
    line_start = tokens[start_idx]["start"]
    last = len(tokens) - 1
    remaining = tokens[last]["end"] - line_start
    if remaining <= soft_cap + 1e-6:
        return last

    limit_idx = start_idx
    for index in range(start_idx, len(tokens)):
        duration = tokens[index]["end"] - line_start
        if duration <= soft_cap + 1e-6:
            limit_idx = index
        else:
            break
    if limit_idx < start_idx:
        return start_idx

    def duration_at(index: int) -> float:
        return tokens[index]["end"] - line_start

    sentence_cuts = []
    pause_cuts = []
    clause_cuts = []
    for index in range(start_idx, limit_idx + 1):
        duration = duration_at(index)
        if duration + 1e-6 < min_seconds:
            continue
        if index < last:
            gap = tokens[index + 1]["start"] - tokens[index]["end"]
        else:
            gap = 0.0
        if _token_closes_sentence(tokens, index):
            sentence_cuts.append((index, duration, gap))
        if gap >= pause_seconds:
            pause_cuts.append((index, duration, gap))
        if _token_closes_clause(tokens, index):
            clause_cuts.append((index, duration, gap))

    def pick_near_target(cuts: list[tuple[int, float, float]], prefer_max: bool) -> int | None:
        if not cuts:
            return None
        in_band = [row for row in cuts if row[1] <= max_seconds + 1e-6]
        pool = in_band or cuts
        if prefer_max:
            pool = sorted(pool, key=lambda row: (abs(row[1] - target_seconds), -row[1], -row[2]))
        else:
            pool = sorted(pool, key=lambda row: (abs(row[1] - target_seconds), -row[2], -row[1]))
        return pool[0][0]

    chosen = pick_near_target(sentence_cuts, prefer_max=True)
    if chosen is not None:
        return chosen
    if pause_cuts:
        pause_cuts.sort(key=lambda row: (-row[2], abs(row[1] - target_seconds), -row[1]))
        return pause_cuts[0][0]
    chosen = pick_near_target(clause_cuts, prefer_max=False)
    if chosen is not None:
        return chosen
    return limit_idx


def split_window_tokens(
    words: list[dict] | None,
    window_start: float,
    window_end: float,
    speaker: str | None = None,
    *,
    language: str = COHERE_LANGUAGE,
    min_seconds: float = LINE_MIN_SECONDS,
    target_seconds: float = LINE_TARGET_SECONDS,
    max_seconds: float = LINE_MAX_SECONDS,
    soft_cap: float = LINE_SOFT_CAP,
    pause_seconds: float = CUT_PAUSE_SECONDS,
    merge_seconds: float = LINE_MERGE_SECONDS,
) -> list[dict]:
    """Split one long window into ~6-12 s lines using ASR word timestamps.

    Cuts prefer sentence-ending punctuation near the target duration, then the largest
    inter-word pause, then clause punctuation. Every piece keeps the parent speaker.
    """
    tokens = []
    for token in normalize_word_tokens(words):
        start = min(max(token["start"], float(window_start)), float(window_end))
        end = min(max(token["end"], start), float(window_end))
        if end <= start and not token["text"]:
            continue
        tokens.append({"text": token["text"], "start": start, "end": max(end, start)})
    if not tokens:
        return []

    lines: list[dict] = []
    index = 0
    while index < len(tokens):
        cut = _choose_cut(
            tokens,
            index,
            min_seconds=min_seconds,
            target_seconds=target_seconds,
            max_seconds=max_seconds,
            soft_cap=soft_cap,
            pause_seconds=pause_seconds,
        )
        while cut + 1 < len(tokens) and tokens[cut + 1]["text"] in (
            _JA_SENTENCE_MARKS | _JA_CLAUSE_MARKS
        ):
            cut += 1
        row = _line_from_tokens(tokens[index : cut + 1], speaker, language)
        if row:
            row["end"] = min(float(window_end), row["end"])
            lines.append(row)
        index = cut + 1

    merged: list[dict] = []
    for line in lines:
        duration = line["end"] - line["start"]
        if (
            merged
            and duration < merge_seconds
            and line["end"] - merged[-1]["start"] <= soft_cap
            and line["start"] - merged[-1]["end"] <= pause_seconds
        ):
            prev = merged[-1]
            prev["end"] = line["end"]
            prev["text"] = join_tokens([prev["text"], line["text"]], language)
            continue
        merged.append(dict(line))
    return merged


def group_word_timestamps(
    words: list[dict],
    *,
    language: str = COHERE_LANGUAGE,
    min_seconds: float = LINE_MIN_SECONDS,
    max_seconds: float = LINE_MAX_SECONDS,
    pause_seconds: float = LINE_PAUSE_SECONDS,
    merge_seconds: float = LINE_MERGE_SECONDS,
) -> list[dict]:
    """Group Cohere token timestamps into natural ~6–12 s lines.

    Japanese is timed token by token. Lines split on a pause, on sentence-ending
    punctuation once the line is long enough, or when the line would exceed max_seconds.
    Very short leftovers join a neighbour when the combined line stays within max_seconds.
    """
    tokens = normalize_word_tokens(words)
    if not tokens:
        return []

    def flush(buf: list[dict]) -> dict | None:
        if not buf:
            return None
        text = join_tokens([item["text"] for item in buf], language)
        if not text:
            return None
        return {
            "start": buf[0]["start"],
            "end": max(buf[-1]["end"], buf[0]["start"] + 0.2),
            "text": text,
            "speaker": None,
        }

    lines: list[dict] = []
    buf: list[dict] = []
    for token in tokens:
        if buf:
            gap = token["start"] - buf[-1]["end"]
            duration = buf[-1]["end"] - buf[0]["start"]
            would = token["end"] - buf[0]["start"]
            ended = bool(_JA_LINE_END.search(buf[-1]["text"]))
            if gap >= pause_seconds or would > max_seconds or (ended and duration >= min_seconds):
                row = flush(buf)
                if row:
                    lines.append(row)
                buf = []
        buf.append(token)
    row = flush(buf)
    if row:
        lines.append(row)

    merged: list[dict] = []
    for line in lines:
        if (
            merged
            and (
                line["end"] - line["start"] < merge_seconds
                or merged[-1]["end"] - merged[-1]["start"] < merge_seconds
            )
            and line["end"] - merged[-1]["start"] <= max_seconds
            and line["start"] - merged[-1]["end"] <= pause_seconds
        ):
            prev = merged[-1]
            prev["end"] = line["end"]
            prev["text"] = join_tokens([prev["text"], line["text"]], language)
            continue
        merged.append(dict(line))
    return merged


def resolve_asr_model(model_id: str | None = None) -> str:
    wanted = (model_id or os.environ.get("ASR_MODEL") or DEFAULT_ASR_MODEL).strip()
    if not wanted or "cohere" in wanted.lower():
        return COHERE_MODEL
    return wanted


def resolve_language(language: str | None) -> str:
    code = (language or COHERE_LANGUAGE).strip().lower().split("-")[0]
    if code not in ASR_LANGUAGES:
        raise ValueError(
            f"Cohere Transcribe does not support source language '{code}'. "
            f"Supported: {', '.join(ASR_LANGUAGES)}."
        )
    return code


def load_silero_vad():
    """Load Silero VAD from ONNX. The default JIT weights fail on recent PyTorch."""
    global _SILERO_MODEL
    if _SILERO_MODEL is not None:
        return _SILERO_MODEL
    from silero_vad import load_silero_vad as _load

    _SILERO_MODEL = _load(onnx=True)
    return _SILERO_MODEL


def speech_timestamps(audio, sr: int = 16000) -> list[dict]:
    import torch
    from silero_vad import get_speech_timestamps

    model = load_silero_vad()
    wav = audio if hasattr(audio, "dtype") else torch.tensor(audio)
    if not torch.is_tensor(wav):
        wav = torch.tensor(wav, dtype=torch.float32)
    stamps = get_speech_timestamps(
        wav,
        model,
        sampling_rate=sr,
        return_seconds=True,
        **SILERO_VAD_PARAMETERS,
    )
    return [{"start": float(row["start"]), "end": float(row["end"])} for row in stamps or []]


def load_cohere(model_id: str | None = None):
    """Load Cohere Transcribe 2.0 once per process. Weights cache under HF_HOME."""
    global _COHERE_PROCESSOR, _COHERE_MODEL
    wanted = resolve_asr_model(model_id)
    if _COHERE_PROCESSOR is not None and _COHERE_MODEL is not None:
        return _COHERE_PROCESSOR, _COHERE_MODEL
    import torch
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

    cache = _hf_cache_dir()
    _COHERE_PROCESSOR = AutoProcessor.from_pretrained(wanted, cache_dir=cache)
    dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
    kwargs = {"cache_dir": cache, "torch_dtype": dtype}
    if torch.cuda.is_available():
        kwargs["device_map"] = "auto"
    _COHERE_MODEL = AutoModelForSpeechSeq2Seq.from_pretrained(wanted, **kwargs)
    return _COHERE_PROCESSOR, _COHERE_MODEL


def _decode_transcript(processor, outputs, inputs) -> str:
    sequences = getattr(outputs, "sequences", outputs)
    decoded = processor.decode(
        sequences,
        skip_special_tokens=True,
        audio_chunk_index=inputs.get("audio_chunk_index")
        if isinstance(inputs, dict)
        else getattr(inputs, "audio_chunk_index", None),
    )
    if isinstance(decoded, list):
        return str(decoded[0] or "").strip() if decoded else ""
    return str(decoded or "").strip()


def _timestamp_chunks(aligned) -> list[dict]:
    if aligned is None:
        return []
    if isinstance(aligned, list):
        if not aligned:
            return []
        first = aligned[0]
        if isinstance(first, dict) and "chunks" in first:
            chunks = []
            for item in aligned:
                chunks.extend(item.get("chunks") or [])
            return chunks
        return [row for row in aligned if isinstance(row, dict)]
    if isinstance(aligned, dict):
        return list(aligned.get("chunks") or [])
    return []


def transcribe_clip(
    audio, *, timestamps: bool = False, model_id: str | None = None, language: str = COHERE_LANGUAGE
) -> tuple[str, list[dict]]:
    """Transcribe one 16 kHz mono clip with Cohere Transcribe 2.0 in verbatim mode."""
    processor, model = load_cohere(model_id)
    inputs = processor.apply_transcription_request(
        audio,
        language=language,
        transcript_mode=COHERE_TRANSCRIPT_MODE,
    )
    device = getattr(model, "device", None)
    dtype = getattr(model, "dtype", None)
    if hasattr(inputs, "to") and device is not None:
        inputs = inputs.to(device, dtype=dtype) if dtype is not None else inputs.to(device)
    generate_kwargs = {}
    if timestamps:
        generate_kwargs["return_alignment_logits"] = True
    outputs = model.generate(**inputs, **generate_kwargs)
    text = _decode_transcript(processor, outputs, inputs)
    words: list[dict] = []
    if timestamps:
        transcripts = processor.decode(
            getattr(outputs, "sequences", outputs), skip_special_tokens=True
        )
        aligned = processor.align_word_timestamps(
            transcripts,
            outputs.alignment_logits,
            inputs["attention_mask"],
            language=language,
            audio_chunk_index=inputs["audio_chunk_index"],
        )
        words = _timestamp_chunks(aligned)
        if not text:
            text = join_tokens([_word_text(row) for row in words], language)
    return text, words


def slice_audio(audio, sr: int, start: float, end: float, pad: float = WINDOW_PAD_SECONDS):
    begin = max(0, int((start - pad) * sr))
    finish = min(int(audio.size), int((end + pad) * sr) + 1)
    if finish <= begin:
        finish = min(int(audio.size), begin + 1)
    return audio[begin:finish]


def chunk_asr_jobs(
    jobs: list[dict],
    size: int = DEFAULT_ASR_BATCH,
    workers: int = DEFAULT_ASR_WORKERS,
) -> list[list[dict]]:
    """Split Cohere clips into ordered GPU batches, balanced across at most `workers`."""
    n = len(jobs)
    if n == 0:
        return []
    size = max(1, int(size))
    workers = max(1, min(int(workers), DEFAULT_ASR_WORKERS))
    n_chunks = min(workers, max(1, (n + size - 1) // size))
    base, extra = divmod(n, n_chunks)
    chunks: list[list[dict]] = []
    index = 0
    for i in range(n_chunks):
        take = base + (1 if i < extra else 0)
        chunks.append(jobs[index : index + take])
        index += take
    return chunks


def plan_vad_jobs(speech: list[dict]) -> list[dict]:
    """One Cohere clip per VAD speech piece. Used only on the no-VTT path."""
    jobs = []
    for region in speech:
        start = float(region["start"])
        end = float(region["end"])
        pauses = pauses_from_speech(speech, start, end)
        for piece_start, piece_end in split_long_window(start, end, pauses):
            jobs.append(
                {
                    "id": len(jobs),
                    "role": "vad",
                    "start": piece_start,
                    "end": piece_end,
                    "pad": 0.0,
                    "timestamps": True,
                }
            )
    return jobs


def results_by_id(rows: list[dict]) -> dict[int, dict]:
    """Index worker replies by clip id. Missing or duplicate ids fail the job."""
    out: dict[int, dict] = {}
    for row in rows:
        clip_id = int(row["id"])
        if clip_id in out:
            raise RuntimeError(f"ASR worker returned clip {clip_id} twice.")
        out[clip_id] = row
    return out


def _require_result(results: dict[int, dict], clip_id: int) -> dict:
    if clip_id not in results:
        raise RuntimeError(f"ASR worker dropped clip {clip_id}.")
    return results[clip_id]


def collect_words(jobs: list[dict], results: dict[int, dict]) -> list[dict]:
    """All ASR word timestamps on the lecture clock."""
    words: list[dict] = []
    for job in jobs:
        result = _require_result(results, int(job["id"]))
        stamps = list(result.get("words") or [])
        text = str(result.get("text") or "").strip()
        if stamps:
            words.extend(shift_word_timestamps(stamps, max(0.0, float(job["start"]))))
        elif text:
            words.append({"text": text, "start": float(job["start"]), "end": float(job["end"])})
    return normalize_word_tokens(words)


def assemble_vad_segments(
    jobs: list[dict], results: dict[int, dict], language: str = COHERE_LANGUAGE
) -> list[dict]:
    return group_word_timestamps(collect_words(jobs, results), language=language)
