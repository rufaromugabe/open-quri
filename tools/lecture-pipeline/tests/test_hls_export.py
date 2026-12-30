"""HLS export tests use small generated media, no course data."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from quri_lecture_pipeline.hls_export import (
    default_audio_master,
    export_hls,
    max_keyframe_gap,
    playlist_segments,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are required",
)


def _make(path: Path, *, gop: int, freq: int, seconds: int = 24) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=320x180:rate=25:duration={seconds}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={freq}:duration={seconds}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-g",
            str(gop),
            "-keyint_min",
            str(gop),
            "-sc_threshold",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
    )


def _bundle(tmp_path: Path, gop: int) -> Path:
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    _make(bundle / "original-ja.mp4", gop=gop, freq=440)
    _make(bundle / "dubbed-en.mp4", gop=gop, freq=660)
    (bundle / "recording.json").write_text(
        json.dumps(
            {
                "sourceLocale": "ja",
                "media": {
                    "ja": {"videoUrl": "original-ja.mp4"},
                    "en": {"videoUrl": "dubbed-en.mp4"},
                },
            }
        ),
        encoding="utf-8",
    )
    return bundle


def test_reencodes_when_keyframes_are_far_apart(tmp_path: Path) -> None:
    bundle = _bundle(tmp_path, gop=250)
    report = export_hls(bundle)
    assert report["reencoded"] is True
    assert report["sharedVideo"] is True
    assert report["problems"] == []
    hls = bundle / "hls"
    names = sorted(p.name for p in hls.iterdir())
    assert "stream_video.m4s" in names
    assert "stream_audio_ja.m4s" in names and "stream_audio_en.m4s" in names
    assert len(list(hls.glob("stream_video*"))) == 2  # one playlist and one media file
    for locale in ("ja", "en"):
        text = (hls / f"{locale}.m3u8").read_text(encoding="utf-8")
        assert "EXT-X-BYTERANGE" not in text
        assert f'LANGUAGE="{locale}"' in text
    en = (hls / "en.m3u8").read_text(encoding="utf-8")
    en_line = next(line for line in en.splitlines() if 'LANGUAGE="en"' in line)
    ja_line = next(line for line in en.splitlines() if 'LANGUAGE="ja"' in line)
    assert "DEFAULT=YES" in en_line and "DEFAULT=NO" in ja_line
    video_pl = (hls / "stream_video.m3u8").read_text(encoding="utf-8")
    segments = playlist_segments(video_pl)
    assert len(segments) >= 4
    assert max(d for d, _l, _o in segments) <= 6.5
    assert all(length > 0 for _d, length, _o in segments)
    assert report["bytesPerSecond"] < 64 * 1024


def test_stream_copies_when_keyframes_are_close(tmp_path: Path) -> None:
    bundle = _bundle(tmp_path, gop=125)
    report = export_hls(bundle)
    assert report["reencoded"] is False
    assert report["problems"] == []
    assert (bundle / "hls" / "en.m3u8").is_file()


def test_playlist_helpers() -> None:
    text = "\n".join(
        [
            "#EXTM3U",
            '#EXT-X-MAP:URI="stream_video.m4s",BYTERANGE="700@0"',
            "#EXTINF:5.000,",
            "#EXT-X-BYTERANGE:1000@700",
            "stream_video.m4s",
            "#EXTINF:4.000,",
            "#EXT-X-BYTERANGE:800",
            "stream_video.m4s",
        ]
    )
    assert playlist_segments(text) == [(5.0, 1000, 700), (4.0, 800, 1700)]
    master = '#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",LANGUAGE="ja",DEFAULT=YES,URI="a.m3u8"\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",LANGUAGE="en",DEFAULT=NO,URI="b.m3u8"\n'
    out = default_audio_master(master, "en")
    assert 'LANGUAGE="en",DEFAULT=YES' in out
    assert 'LANGUAGE="ja",DEFAULT=NO' in out
    assert max_keyframe_gap([0.0, 5.0, 10.0]) == 5.0
