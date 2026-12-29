"""ffmpeg helpers. Every audio export is 48 kHz."""

from __future__ import annotations

import subprocess
from pathlib import Path

SR = 48_000


class MediaError(RuntimeError):
    pass


def _run(args: list[str]) -> str:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip().splitlines()
        raise MediaError(" ".join(tail[-8:])[:700] or f"command failed: {args[0]}")
    return result.stdout


def probe_duration(path: Path) -> float:
    out = _run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]
    )
    try:
        return float(out.strip())
    except ValueError as exc:
        raise MediaError(f"could not read duration of {path.name}") from exc


def extract_wav(source: Path, dest: Path) -> Path:
    """Source audio as 48 kHz mono 16-bit PCM."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.stem + ".part.wav")
    _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(tmp),
        ]
    )
    tmp.replace(dest)
    return dest


def write_m4a(wav: Path, dest: Path) -> Path:
    """Compressed 48 kHz copy of the source audio for upload."""
    tmp = dest.with_name(dest.stem + ".part.m4a")
    _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(wav),
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-movflags",
            "+faststart",
            str(tmp),
        ]
    )
    tmp.replace(dest)
    return dest


def mux_dub(video: Path, pcm: Path, dest: Path, duration: float) -> Path:
    """Copy the picture and replace its audio with the dubbed 48 kHz track."""
    tmp = dest.with_name(dest.stem + ".part.mp4")
    head = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(video),
        "-f",
        "s16le",
        "-ar",
        "48000",
        "-ac",
        "1",
        "-i",
        str(pcm),
        "-filter_complex",
        "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,"
        "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[mix]",
        "-map",
        "0:v:0",
        "-map",
        "[mix]",
    ]
    tail = [
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-t",
        f"{duration:.3f}",
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    try:
        _run([*head, "-c:v", "copy", *tail])
    except MediaError:
        _run(
            [
                *head,
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                *tail,
            ]
        )
    tmp.replace(dest)
    return dest
