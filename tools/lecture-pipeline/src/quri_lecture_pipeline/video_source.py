"""Classify and download lecture videos from Zoom, YouTube, Vimeo, direct files, or any yt-dlp site."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import httpx

from .quri_source import UA, QuriSourceError, is_zoom_recording_url, redact_zoom_url

VideoProvider = Literal["zoom", "youtube", "vimeo", "direct", "generic"]

DIRECT_VIDEO_EXTENSIONS = (".mp4", ".m4v", ".mov", ".webm", ".mkv")
YTDLP_FORMAT = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
YTDLP_MISSING = (
    "yt-dlp is not installed, but it is needed to download this video URL. "
    "Install it with `pip install yt-dlp` or `uv pip install yt-dlp` "
    "(or pass a local file with --video)."
)
_YOUTUBE_HOSTS = ("youtube.com", "youtube-nocookie.com", "youtu.be")
_VIMEO_HOSTS = ("vimeo.com",)


def is_http_url(value: object) -> bool:
    return isinstance(value, str) and value.strip().lower().startswith(("http://", "https://"))


def _host_matches(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def classify_video_url(url: object, *, allow_generic: bool = True) -> VideoProvider | None:
    """Return the provider for an http(s) video URL, or None if it is not one.

    With ``allow_generic=False`` (used for auto-discovery) unknown http(s) links return None,
    so ordinary course links are never mistaken for videos.
    """
    if not is_http_url(url):
        return None
    text = str(url).strip()
    if is_zoom_recording_url(text):
        return "zoom"
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if _host_matches(host, _YOUTUBE_HOSTS):
        return "youtube"
    if _host_matches(host, _VIMEO_HOSTS):
        return "vimeo"
    if parsed.path.lower().endswith(DIRECT_VIDEO_EXTENSIONS):
        return "direct"
    return "generic" if allow_generic else None


def redact_video_url(url: str) -> str:
    return redact_zoom_url(url)


def _direct_suffix(url: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    return suffix if suffix in DIRECT_VIDEO_EXTENSIONS else ".mp4"


def _download_direct(url: str, dest: Path, stem: str, client: httpx.Client | None) -> Path:
    target = dest / f"{stem}{_direct_suffix(url)}"
    owns = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=120, headers={"User-Agent": UA})
    try:
        with http.stream("GET", url) as stream:
            if stream.status_code >= 400:
                raise QuriSourceError(f"Could not download video (HTTP {stream.status_code}).")
            with target.open("wb") as handle:
                for chunk in stream.iter_bytes(256 * 1024):
                    handle.write(chunk)
    except httpx.HTTPError as exc:
        target.unlink(missing_ok=True)
        raise QuriSourceError(f"Could not download video ({exc.__class__.__name__}).") from exc
    finally:
        if owns:
            http.close()
    return target


def build_ytdlp_command(
    url: str, dest: Path, stem: str, *, password: str | None = None, executable: str = "yt-dlp"
) -> list[str]:
    cmd = [
        executable,
        "--no-playlist",
        "--no-progress",
        "-f",
        YTDLP_FORMAT,
        "--merge-output-format",
        "mp4",
        "-o",
        str(dest / f"{stem}.%(ext)s"),
    ]
    if password:
        cmd += ["--video-password", password]
    cmd.append(url)
    return cmd


def _download_with_ytdlp(
    url: str,
    dest: Path,
    stem: str,
    *,
    password: str | None,
    runner: Callable[..., subprocess.CompletedProcess] | None,
) -> Path:
    executable = shutil.which("yt-dlp")
    if executable is None:
        raise QuriSourceError(YTDLP_MISSING)
    run = runner or subprocess.run
    cmd = build_ytdlp_command(url, dest, stem, password=password, executable=executable)
    try:
        proc = run(cmd, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise QuriSourceError(f"Could not run yt-dlp ({exc.__class__.__name__}).") from exc
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        detail = " ".join(line.strip() for line in tail)
        if password:
            detail = detail.replace(password, "***")
        raise QuriSourceError(
            f"yt-dlp failed for {redact_video_url(url)} (exit {proc.returncode}). {detail}".strip()
        )
    produced = sorted(p for p in dest.glob(f"{stem}.*") if p.suffix.lower() != ".part")
    mp4 = dest / f"{stem}.mp4"
    if mp4.is_file():
        return mp4
    if produced:
        return produced[0]
    raise QuriSourceError(f"yt-dlp finished but wrote no video file into {dest}.")


def download_video_url(
    url: str,
    dest: Path,
    *,
    password: str | None = None,
    stem: str = "source-video",
    client: httpx.Client | None = None,
    runner: Callable[..., subprocess.CompletedProcess] | None = None,
) -> Path:
    """Download a video URL into ``dest`` and return the saved file path.

    Direct video files (.mp4/.m4v/.mov/.webm/.mkv) are streamed over HTTP; everything else
    (YouTube, Vimeo, Zoom, OCW, other yt-dlp sites) goes through yt-dlp as MP4.
    """
    provider = classify_video_url(url)
    if provider is None:
        raise QuriSourceError("Video URL must start with http:// or https://.")
    dest.mkdir(parents=True, exist_ok=True)
    if provider == "direct":
        return _download_direct(url.strip(), dest, stem, client)
    return _download_with_ytdlp(url.strip(), dest, stem, password=password, runner=runner)


def download_file_url(url: str, target: Path, *, client: httpx.Client | None = None) -> Path:
    """Download a remote file (e.g. a slide PDF) to ``target``."""
    owns = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=120, headers={"User-Agent": UA})
    try:
        response = http.get(url)
        if response.status_code >= 400:
            raise QuriSourceError(f"Could not download {url} (HTTP {response.status_code}).")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(response.content)
    except httpx.HTTPError as exc:
        raise QuriSourceError(f"Could not download {url} ({exc.__class__.__name__}).") from exc
    finally:
        if owns:
            http.close()
    return target
