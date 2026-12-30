"""Byte-range fMP4 HLS export for lecture recordings.

Writes an hls folder next to the MP4 files of a recording bundle: the shared
picture once, one audio file per language, and small playlists with exact byte
ranges. Each language playlist is the master with that language as default audio.
The picture is stream-copied when keyframes are close enough, otherwise it is
re-encoded locally with a keyframe every segment. MP4 files stay as the fallback.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

SEGMENT_SECONDS = 5
MAX_SEGMENT_SECONDS = 6.5
# Leave room under a ~80 KB/s link for slide images: video plus the largest audio track.
MAX_TOTAL_BYTES_PER_SEC = 64 * 1024
_LOCALE_RE = re.compile(r"^[a-z]{2,3}(-[a-z0-9]+)?$")


class HlsExportError(RuntimeError):
    pass


def _run(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise HlsExportError(f"{cmd[0]} failed: {proc.stderr.strip()[-800:]}")
    return proc.stdout


def probe_streams(path: Path) -> list[dict]:
    out = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=index,codec_type,codec_name,bit_rate",
            "-of",
            "json",
            str(path),
        ]
    )
    return json.loads(out).get("streams", [])


def keyframe_times(path: Path) -> list[float]:
    out = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-skip_frame",
            "nokey",
            "-show_entries",
            "frame=pts_time",
            "-of",
            "csv=p=0",
            str(path),
        ]
    )
    times = []
    for line in out.splitlines():
        value = line.strip().strip(",")
        try:
            times.append(float(value))
        except ValueError:
            pass
    return times


def max_keyframe_gap(times: list[float], duration: float | None = None) -> float:
    if len(times) < 2:
        return float("inf")
    gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
    if duration is not None and duration > times[-1]:
        gaps.append(duration - times[-1])
    return max(gaps)


def duration_seconds(path: Path) -> float:
    out = _run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]
    )
    try:
        return float(out.strip())
    except ValueError:
        return 0.0


def video_md5(path: Path) -> str:
    return _run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-c", "copy", "-f", "md5", "-"]
    ).strip()


def bundle_tracks(bundle: Path) -> tuple[str, dict[str, Path]]:
    """Locale -> media file from recording.json (relative videoUrl only)."""
    data = json.loads((bundle / "recording.json").read_text(encoding="utf-8"))
    tracks: dict[str, Path] = {}
    for locale, track in (data.get("media") or {}).items():
        url = track.get("videoUrl") if isinstance(track, dict) else None
        if not isinstance(url, str) or url.startswith(("http://", "https://", "/")):
            continue
        path = bundle / url.lstrip("./")
        if path.is_file() and _LOCALE_RE.match(locale):
            tracks[locale] = path
    return str(data.get("sourceLocale") or ""), tracks


def _has_audio(path: Path) -> bool:
    return any(s.get("codec_type") == "audio" for s in probe_streams(path))


def _fps(path: Path) -> float:
    out = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=avg_frame_rate",
            "-of",
            "csv=p=0",
            str(path),
        ]
    ).strip()
    try:
        num, den = out.split("/")
        return float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        return 25.0


def _encode_picture(src: Path, dest: Path, crf: int) -> None:
    gop = max(1, round(_fps(src) * SEGMENT_SECONDS))
    _run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-map",
            "0:v:0",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            str(crf),
            "-g",
            str(gop),
            "-keyint_min",
            str(gop),
            "-sc_threshold",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(dest),
        ]
    )


def _package(picture: Path, audio: list[tuple[str, Path]], dest: Path) -> None:
    tmp = dest.parent / f".{dest.name}.hls"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    try:
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(picture)]
        for _locale, path in audio:
            cmd += ["-i", str(path)]
        cmd += ["-map", "0:v:0"]
        for index in range(len(audio)):
            cmd += ["-map", f"{index + 1}:a:0"]
        cmd += ["-c:v", "copy", "-c:a", "copy", "-f", "hls", "-hls_time", str(SEGMENT_SECONDS)]
        cmd += ["-hls_playlist_type", "vod", "-hls_segment_type", "fmp4"]
        cmd += ["-hls_flags", "single_file+independent_segments", "-master_pl_name", "master.m3u8"]
        maps = ["v:0,agroup:aud,name:video"]
        for index, (locale, _path) in enumerate(audio):
            default = ",default:yes" if index == 0 else ""
            maps.append(f"a:{index},agroup:aud,language:{locale},name:audio_{locale}{default}")
        cmd += ["-var_stream_map", " ".join(maps), str(tmp / "stream_%v.m3u8")]
        _run(cmd)
        if not (tmp / "master.m3u8").is_file():
            raise HlsExportError("ffmpeg did not write an HLS master playlist.")
        dest.mkdir(parents=True, exist_ok=True)
        for old in dest.iterdir():
            if old.is_dir():
                shutil.rmtree(old)
            else:
                old.unlink()
        for item in tmp.iterdir():
            shutil.move(str(item), dest / item.name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


_ATTR = re.compile(r'([A-Z0-9-]+)=("(?:[^"\\]|\\.)*"|[^,]*)')


def default_audio_master(master_text: str, locale: str) -> str:
    """Master playlist whose default audio rendition is locale."""
    lines = []
    for line in master_text.splitlines():
        if line.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in line:
            attrs = [(m.group(1), m.group(2)) for m in _ATTR.finditer(line.split(":", 1)[1])]
            mapped = {k: v.strip('"') for k, v in attrs}
            flag = "YES" if mapped.get("LANGUAGE", "").lower() == locale.lower() else "NO"
            rewritten = []
            seen = set()
            for key, value in attrs:
                if key in {"DEFAULT", "AUTOSELECT"}:
                    rewritten.append(f"{key}={flag}")
                else:
                    rewritten.append(f"{key}={value}")
                seen.add(key)
            for key in ("DEFAULT", "AUTOSELECT"):
                if key not in seen:
                    rewritten.append(f"{key}={flag}")
            line = "#EXT-X-MEDIA:" + ",".join(rewritten)
        lines.append(line)
    return "\n".join(lines) + "\n"


def playlist_segments(text: str) -> list[tuple[float, int, int | None]]:
    """(duration, length, offset) per segment; length -1 for a whole-file segment."""
    segments: list[tuple[float, int, int | None]] = []
    pending: float | None = None
    next_offset = 0
    byte_range: tuple[int, int] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#EXTINF:"):
            pending = float(line[len("#EXTINF:") :].split(",")[0])
        elif line.startswith("#EXT-X-BYTERANGE:"):
            spec = line.split(":", 1)[1]
            if "@" in spec:
                length, offset = spec.split("@")
                next_offset = int(offset)
            else:
                length = spec
            byte_range = (int(length), next_offset)
            next_offset += int(length)
        elif line and not line.startswith("#") and pending is not None:
            if byte_range:
                segments.append((pending, byte_range[0], byte_range[1]))
            else:
                segments.append((pending, -1, None))
            pending = None
            byte_range = None
    return segments


def check_hls_folder(folder: Path) -> dict:
    """Validate playlists: byte ranges inside files, segments near the target length."""
    report: dict = {"playlists": {}, "problems": []}
    for playlist in sorted(folder.glob("stream_*.m3u8")):
        text = playlist.read_text(encoding="utf-8")
        segments = playlist_segments(text)
        media = re.search(r"^(?!#)(.+)$", text, re.M)
        target = folder / media.group(1).strip() if media else None
        size = target.stat().st_size if target and target.is_file() else 0
        longest = max((d for d, _l, _o in segments), default=0.0)
        for _d, length, offset in segments:
            if length >= 0 and offset is not None and offset + length > size:
                report["problems"].append(f"{playlist.name}: byte range past end of file")
                break
        if "#EXT-X-MAP" not in text:
            report["problems"].append(f"{playlist.name}: not fMP4 (no EXT-X-MAP)")
        if not segments or any(length < 0 for _d, length, _o in segments):
            report["problems"].append(f"{playlist.name}: segments are not byte ranges")
        report["playlists"][playlist.name] = {
            "segments": len(segments),
            "longest": round(longest, 3),
            "bytes": size,
        }
        if longest > MAX_SEGMENT_SECONDS + 1.0:
            report["problems"].append(f"{playlist.name}: segment of {longest:.1f}s")
    return report


def export_hls(bundle: Path, *, crf: int = 23, force_reencode: bool = False) -> dict:
    source_locale, tracks = bundle_tracks(bundle)
    if not tracks:
        raise HlsExportError(f"No local media files listed in {bundle / 'recording.json'}")
    order = [source_locale] + [k for k in tracks if k != source_locale]
    ordered = [(loc, tracks[loc]) for loc in order if loc in tracks]
    picture_src = ordered[0][1]
    shared = all(video_md5(path) == video_md5(picture_src) for _loc, path in ordered[1:])
    audio = [(loc, path) for loc, path in ordered if _has_audio(path)]
    if not audio:
        raise HlsExportError("No audio tracks found.")
    duration = duration_seconds(picture_src)
    gap = max_keyframe_gap(keyframe_times(picture_src), duration)
    reencode = force_reencode or gap > MAX_SEGMENT_SECONDS
    work = bundle / ".hls-work"
    work.mkdir(exist_ok=True)
    rate = 0.0
    used_crf: int | None = None
    try:
        picture = picture_src
        if reencode:
            used_crf = crf
            picture = work / "picture.mp4"
            _encode_picture(picture_src, picture, used_crf)
        dest = bundle / "hls"
        for _attempt in range(3):
            _package(picture, audio, dest)
            total = (dest / "stream_video.m4s").stat().st_size
            audio_sizes = [p.stat().st_size for p in dest.glob("stream_audio_*.m4s")]
            rate = (total + max(audio_sizes, default=0)) / duration if duration else 0
            if rate <= MAX_TOTAL_BYTES_PER_SEC or not reencode:
                break
            used_crf = (used_crf or crf) + 3
            _encode_picture(picture_src, picture, used_crf)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    master = (dest / "master.m3u8").read_text(encoding="utf-8")
    for locale, _path in audio:
        (dest / f"{locale}.m3u8").write_text(default_audio_master(master, locale), encoding="utf-8")
    report = check_hls_folder(dest)
    report.update(
        {
            "sharedVideo": shared,
            "reencoded": reencode,
            "crf": used_crf,
            "maxSourceKeyframeGap": None if gap == float("inf") else round(gap, 3),
            "bytesPerSecond": round(rate, 1),
            "audio": [loc for loc, _ in audio],
        }
    )
    if not shared:
        report["problems"].append(
            "video streams differ between language files; used the source video"
        )
    if rate > MAX_TOTAL_BYTES_PER_SEC:
        report["problems"].append(f"average {rate / 1024:.1f} KB/s is not well under 80 KB/s")
    return report
