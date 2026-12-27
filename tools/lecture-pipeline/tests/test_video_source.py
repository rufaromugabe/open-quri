"""Tests for video URL classification, download dispatch, and CLI video flags (offline)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
import pytest

from quri_lecture_pipeline import video_source
from quri_lecture_pipeline.cli import build_ingest_parser, build_parser, main, resolve_video_input
from quri_lecture_pipeline.quri_source import QuriSourceError
from quri_lecture_pipeline.video_source import (
    YTDLP_FORMAT,
    classify_video_url,
    download_file_url,
    download_video_url,
)

SAMPLE_VTT = """WEBVTT

1
00:00:00.000 --> 00:00:05.000
Speaker: テストです。
"""
YT = "https://www.youtube.com/watch?v=synthetic123"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.zoom.us/rec/share/synthetic-token", "zoom"),
        ("https://zoom.us/rec/play/abc", "zoom"),
        (YT, "youtube"),
        ("https://youtu.be/synthetic123", "youtube"),
        ("https://www.youtube.com/live/synthetic123", "youtube"),
        ("https://www.youtube.com/embed/synthetic123", "youtube"),
        ("https://m.youtube.com/watch?v=synthetic123", "youtube"),
        ("https://vimeo.com/123456789", "vimeo"),
        ("https://player.vimeo.com/video/123456789", "vimeo"),
        ("https://cdn.example.org/lectures/lecture01.mp4", "direct"),
        ("https://cdn.example.org/lectures/lecture01.MP4?sig=abc", "direct"),
        ("https://cdn.example.org/a.webm", "direct"),
        ("https://cdn.example.org/a.mov", "direct"),
        ("https://cdn.example.org/a.m4v", "direct"),
        ("https://cdn.example.org/a.mkv", "direct"),
        ("https://ocw.example.ac.jp/lecture/video-page", "generic"),
        ("http://media.example.org/stream", "generic"),
    ],
)
def test_classify_video_url(url: str, expected: str) -> None:
    assert classify_video_url(url) == expected


def test_classify_rejects_non_urls_and_generic_in_discovery() -> None:
    assert classify_video_url("/local/path/lecture.mp4") is None
    assert classify_video_url(None) is None
    assert classify_video_url("ftp://example.org/a.mp4") is None
    assert classify_video_url("https://example.org/course/page", allow_generic=False) is None
    assert classify_video_url("https://youtu.be/x", allow_generic=False) == "youtube"
    # Look-alike hosts are not YouTube/Vimeo.
    assert classify_video_url("https://notyoutube.com/watch?v=x") == "generic"
    assert classify_video_url("https://example.zoom.us/j/123") == "generic"


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_direct_video_is_streamed_over_http(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v/lecture.webm"
        return httpx.Response(200, content=b"webm-bytes")

    def no_ytdlp(*_args, **_kwargs):
        raise AssertionError("yt-dlp must not run for direct files")

    monkeypatch.setattr(video_source.subprocess, "run", no_ytdlp)
    saved = download_video_url(
        "https://cdn.example.org/v/lecture.webm?token=1",
        tmp_path,
        stem="original-ja",
        client=_mock_client(handler),
    )
    assert saved == tmp_path / "original-ja.webm"
    assert saved.read_bytes() == b"webm-bytes"


def test_direct_video_http_error(tmp_path: Path) -> None:
    client = _mock_client(lambda _request: httpx.Response(404))
    with pytest.raises(QuriSourceError, match="HTTP 404"):
        download_video_url("https://cdn.example.org/missing.mp4", tmp_path, client=client)


def _fake_which(name: str) -> str | None:
    return "/usr/bin/yt-dlp" if name == "yt-dlp" else None


def test_youtube_uses_ytdlp_with_mp4_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def runner(cmd, **_kwargs):
        calls.append(list(cmd))
        (tmp_path / "original-ja.mp4").write_bytes(b"mp4")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(video_source.shutil, "which", _fake_which)
    saved = download_video_url(YT, tmp_path, stem="original-ja", runner=runner)
    assert saved == tmp_path / "original-ja.mp4"
    (cmd,) = calls
    assert cmd[0] == "/usr/bin/yt-dlp"
    assert cmd[-1] == YT
    assert cmd[cmd.index("-f") + 1] == YTDLP_FORMAT
    assert cmd[cmd.index("--merge-output-format") + 1] == "mp4"
    assert "--video-password" not in cmd


def test_zoom_password_is_passed_to_ytdlp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def runner(cmd, **_kwargs):
        calls.append(list(cmd))
        (tmp_path / "source-video.mp4").write_bytes(b"mp4")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(video_source.shutil, "which", _fake_which)
    zoom = "https://example.zoom.us/rec/share/synthetic"
    download_video_url(zoom, tmp_path, password="s3cret", runner=runner)
    cmd = calls[0]
    assert cmd[cmd.index("--video-password") + 1] == "s3cret"


def test_missing_ytdlp_gives_install_hint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(video_source.shutil, "which", lambda _name: None)
    with pytest.raises(QuriSourceError, match=r"pip install yt-dlp.*uv pip install yt-dlp"):
        download_video_url("https://vimeo.com/123", tmp_path)


def test_ytdlp_failure_hides_password(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def runner(cmd, **_kwargs):
        return subprocess.CompletedProcess(cmd, 1, "", "ERROR: wrong password s3cret")

    monkeypatch.setattr(video_source.shutil, "which", _fake_which)
    with pytest.raises(QuriSourceError, match="yt-dlp failed") as exc:
        download_video_url(YT, tmp_path, password="s3cret", runner=runner)
    assert "s3cret" not in str(exc.value)


def test_download_file_url_pdf(tmp_path: Path) -> None:
    client = _mock_client(lambda _request: httpx.Response(200, content=b"%PDF-1.4 test"))
    target = download_file_url(
        "https://example.org/slides.pdf", tmp_path / "slides-ja.pdf", client=client
    )
    assert target.read_bytes().startswith(b"%PDF")


def test_cli_parses_video_url_in_video_and_video_url_flags() -> None:
    base = ["--vtt", "a.vtt", "--out", "o"]
    assert build_parser().parse_args([*base, "--video", YT]).video == YT
    assert build_parser().parse_args([*base, "--video-url", YT]).video_url == YT
    local = build_parser().parse_args([*base, "--video", "lecture.mp4"])
    assert local.video == "lecture.mp4"
    ingest = build_ingest_parser().parse_args(
        [
            "--quri-api-base",
            "http://x",
            "--course",
            "c",
            "--lecture",
            "l",
            "--out",
            "o",
            "--video-url",
            YT,
            "--slides-pdf",
            "https://example.org/slides.pdf",
        ]
    )
    assert ingest.video_url == YT
    assert ingest.slides_pdf == "https://example.org/slides.pdf"
    assert resolve_video_input(None, YT) == YT
    assert resolve_video_input("lecture.mp4", None) == "lecture.mp4"
    with pytest.raises(QuriSourceError):
        resolve_video_input("a.mp4", YT)


def test_cli_downloads_youtube_url_and_remote_slides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vtt = tmp_path / "lecture.vtt"
    vtt.write_text(SAMPLE_VTT, encoding="utf-8")
    out = tmp_path / "bundle"

    def fake_video(url, dest, *, password=None, stem="source-video", **_kwargs):  # noqa: ARG001
        assert url == YT
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / f"{stem}.mp4"
        path.write_bytes(b"mp4")
        return path

    def fake_pdf(url, target, **_kwargs):
        assert url == "https://example.org/slides.pdf"
        target.write_bytes(b"%PDF-1.4 slides")
        return target

    monkeypatch.setattr("quri_lecture_pipeline.cli.download_video_url", fake_video)
    monkeypatch.setattr("quri_lecture_pipeline.cli.download_file_url", fake_pdf)
    rc = main(
        [
            "--vtt",
            str(vtt),
            "--video",
            YT,
            "--slides-pdf",
            "https://example.org/slides.pdf",
            "--out",
            str(out),
        ]
    )
    assert rc == 0
    assert (out / "original-ja.mp4").read_bytes() == b"mp4"
    assert (out / "slides-ja.pdf").read_bytes().startswith(b"%PDF")
    assert json.loads((out / "recording.json").read_text(encoding="utf-8"))["sourceLocale"] == "ja"


def test_cli_copies_local_video(tmp_path: Path) -> None:
    vtt = tmp_path / "lecture.vtt"
    vtt.write_text(SAMPLE_VTT, encoding="utf-8")
    video = tmp_path / "lecture.mp4"
    video.write_bytes(b"local")
    out = tmp_path / "bundle"
    rc = main(["--vtt", str(vtt), "--video", str(video), "--out", str(out)])
    assert rc == 0
    assert (out / "original-ja.mp4").read_bytes() == b"local"


def test_cli_reports_missing_local_video(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    vtt = tmp_path / "lecture.vtt"
    vtt.write_text(SAMPLE_VTT, encoding="utf-8")
    rc = main(["--vtt", str(vtt), "--video", str(tmp_path / "nope.mp4"), "--out", str(tmp_path)])
    assert rc == 1
    assert "Video file not found" in capsys.readouterr().err
