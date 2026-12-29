"""End-to-end dubbing tests with a mocked GPU endpoint and mocked Gemini."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tarfile
from pathlib import Path

import httpx
import numpy as np
import pytest

from quri_lecture_pipeline import pipeline, translate
from quri_lecture_pipeline.cache import cache_dir_for
from quri_lecture_pipeline.gpu import asr_engine
from quri_lecture_pipeline.gpu.tts_engine import wav_bytes
from quri_lecture_pipeline.gpu_client import GpuClient, GpuError, resolve_endpoint
from quri_lecture_pipeline.pacing import MAX_SPEEDUP, effective_slots, gentle_tempo
from quri_lecture_pipeline.pipeline import DubJob, plan_voice_locales, run_dub
from quri_lecture_pipeline.segment import cues_from_asr
from quri_lecture_pipeline.slides import SlideSegment
from quri_lecture_pipeline.speech import spoken_for_voice

TOKEN = "t" * 32
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is required")


class FakeGpu:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.jobs: dict[str, dict] = {}
        self.fail_tts = False
        self.result = {
            "diarizer": "pyannote",
            "language": "ja",
            "segments": [
                {"start": 0.2, "end": 1.8, "speaker": "Speaker 1", "text": "こんにちは。"},
                {"start": 2.2, "end": 3.6, "speaker": "Speaker 1", "text": "始めます。"},
            ],
            "turns": [{"start": 0.0, "end": 4.0, "speaker": "Speaker 1"}],
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(f"{request.method} {path}")
        if path == "/health":
            return httpx.Response(
                200, json={"ok": True, "hf_token": True, "tts_languages": ["en", "es"]}
            )
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        if path == "/v1/uploads":
            return httpx.Response(200, json={"upload_id": "u1", "chunk_bytes": 1 << 20})
        if path.startswith("/v1/uploads"):
            return httpx.Response(200, json={"ok": True})
        if path == "/v1/asr":
            self.jobs["asr1"] = {"status": "done", "result": self.result}
            return httpx.Response(200, json={"job_id": "asr1"})
        if path == "/v1/tts":
            spec = json.loads(request.content)["spec"]
            self.spec = spec
            status = {"status": "failed", "error": "boom"} if self.fail_tts else {"status": "done"}
            self.jobs["tts1"] = status
            return httpx.Response(200, json={"job_id": "tts1"})
        if path.endswith("/lines.tar"):
            buf = io.BytesIO()
            t = np.arange(22050) / 22050
            take = wav_bytes((0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32))
            with tarfile.open(fileobj=buf, mode="w") as archive:
                for line in self.spec["lines"]:
                    info = tarfile.TarInfo(f"{line['idx']:04d}.wav")
                    info.size = len(take)
                    archive.addfile(info, io.BytesIO(take))
            return httpx.Response(200, content=buf.getvalue())
        if path.startswith("/v1/jobs/"):
            if request.method == "DELETE":
                return httpx.Response(200, json={"ok": True})
            return httpx.Response(200, json=self.jobs[path.rsplit("/", 1)[1]])
        return httpx.Response(404, json={"error": "unknown"})

    def client(self) -> GpuClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handler))
        return GpuClient("https://gpu.test", TOKEN, client=http, poll_seconds=0)


@pytest.fixture
def video(tmp_path: Path) -> Path:
    out = tmp_path / "bundle"
    out.mkdir()
    path = out / "original-ja.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=white:s=160x90:d=4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=300:duration=4",
            "-shortest",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )
    return path


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    prompts: list[str] = []

    def post(url, **kwargs):
        prompt = kwargs["json"]["contents"][0]["parts"][0]["text"]
        prompts.append(prompt)
        n = int(prompt.split("exactly ")[1].split(" ")[0])
        body = {"candidates": [{"content": {"parts": [{"text": json.dumps(["Hello."] * n)}]}}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(translate.httpx, "post", post)
    return prompts


def _job(video: Path) -> DubJob:
    return DubJob(
        out=video.parent,
        video=video,
        source_locale="ja",
        targets=["en", "fr"],
        timeline=[SlideSegment(0.0, 2.0, 1), SlideSegment(2.0, 4.0, 2)],
        slide_documents={"ja": "slides-ja.pdf"},
    )


@needs_ffmpeg
def test_full_dub_lists_only_voiced_tracks(video: Path, gemini: list[str]) -> None:
    gpu = FakeGpu()
    rec = run_dub(_job(video), gpu=gpu.client())
    assert rec.availableLocales == ["ja", "en", "fr"]
    assert set(rec.media) == {"ja", "en"}
    assert rec.media["en"].videoUrl == "dubbed-en.mp4"
    assert rec.media["en"].machineTranslated is True
    assert rec.duration == pytest.approx(4.0, abs=0.1)
    assert [line.slidePage for line in rec.lines] == [1, 2]
    assert rec.slides.documents == {"ja": "slides-ja.pdf"}
    assert gpu.spec["lang"] == "en"
    assert len(gemini) == 2
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=sample_rate",
            "-of",
            "csv=p=0",
            str(video.parent / "dubbed-en.mp4"),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stdout.strip() == "48000"
    assert not (video.parent / "dubbed-fr.mp4").exists()
    assert cache_dir_for(video.parent).is_dir()


@needs_ffmpeg
def test_retry_reuses_finished_stages(video: Path, gemini: list[str]) -> None:
    gpu = FakeGpu()
    gpu.fail_tts = True
    with pytest.raises(GpuError, match="boom"):
        run_dub(_job(video), gpu=gpu.client())
    assert gpu.calls.count("POST /v1/asr") == 1
    gpu.fail_tts = False
    run_dub(_job(video), gpu=gpu.client())
    assert gpu.calls.count("POST /v1/asr") == 1
    assert len(gemini) == 2
    tts_calls = gpu.calls.count("POST /v1/tts")
    run_dub(_job(video), gpu=gpu.client())
    assert gpu.calls.count("POST /v1/tts") == tts_calls


def test_interrupted_asr_job_is_resumed(tmp_path: Path) -> None:
    gpu = FakeGpu()
    gpu.jobs["asr1"] = {"status": "done", "result": gpu.result}
    audio = tmp_path / "a.m4a"
    audio.write_bytes(b"audio")
    (tmp_path / "asr-ja.pending.json").write_text(
        json.dumps({"job_id": "asr1", "uploads": [], "endpoint": "https://gpu.test"})
    )
    result = pipeline.transcribe_cached(gpu.client(), audio, "ja", tmp_path)
    assert result["segments"]
    assert "POST /v1/asr" not in gpu.calls
    assert (tmp_path / "asr-ja.json").is_file()


def test_asr_without_diarization_fails(tmp_path: Path) -> None:
    gpu = FakeGpu()
    gpu.result = {**gpu.result, "diarizer": "zoom"}
    audio = tmp_path / "a.m4a"
    audio.write_bytes(b"audio")
    with pytest.raises(GpuError, match="pyannote"):
        pipeline.transcribe_cached(gpu.client(), audio, "ja", tmp_path)
    assert not (tmp_path / "asr-ja.json").exists()


def test_endpoint_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(GpuError, match="QURI_GPU_ENDPOINT"):
        resolve_endpoint()
    monkeypatch.setenv("QURI_GPU_ENDPOINT", "https://gpu.example/")
    assert resolve_endpoint() == "https://gpu.example"


def test_long_windows_split_on_word_timestamps() -> None:
    words = [{"text": "語", "start": i * 0.5, "end": i * 0.5 + 0.4} for i in range(80)]
    words[19]["text"] = "。"
    result = {
        "language": "ja",
        "segments": [{"start": 0.0, "end": 40.0, "speaker": "Speaker 2", "text": "語" * 80}],
        "words": words,
    }
    cues = cues_from_asr(result)
    assert len(cues) >= 3
    assert all(c.duration <= 15.0 for c in cues)
    assert cues[0].end == pytest.approx(9.9)
    assert {c.speaker for c in cues} == {"Speaker 2"}


def test_asr_helpers_join_by_language() -> None:
    assert asr_engine.join_tokens(["こん", "にちは"], "ja") == "こんにちは"
    assert asr_engine.join_tokens(["hello", "world", "."], "en") == "hello world."
    with pytest.raises(ValueError):
        asr_engine.resolve_language("hi")


def test_pacing_caps_speedup_and_borrows_silence() -> None:
    assert gentle_tempo(10.0, 2.0) == MAX_SPEEDUP
    assert gentle_tempo(4.0, 4.0) == 1.0
    rows = [{"start": 0.0, "end": 2.0}, {"start": 5.0, "end": 6.0}]
    assert effective_slots(rows, 20.0) == [5.0, 7.0]


def test_voice_locale_plan() -> None:
    assert plan_voice_locales(["en", "fr", "ar"], "ja", None) == (["en", "ar"], ["fr"])
    assert plan_voice_locales(["en", "es"], "ja", ["es"]) == (["es"], [])
    assert spoken_for_voice("5 ms", "en") == "5 milliseconds"
    assert spoken_for_voice("5 ms", "es") == "5 ms"


@needs_ffmpeg
def test_ingest_quri_live_path(
    video: Path, gemini: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from quri_lecture_pipeline.cli import ingest_quri

    from .test_dub_cli import make_stub

    gpu = FakeGpu()
    monkeypatch.setattr(pipeline, "GpuClient", gpu.client)
    out = video.parent.parent / "live"
    rc = ingest_quri(
        [
            "--quri-api-base",
            "http://testserver",
            "--course",
            "demo-course",
            "--lecture",
            "lecture-01",
            "--out",
            str(out),
            "--video",
            str(video),
            "--target-lang",
            "en,es",
            "--dub-lang",
            "en",
            "--provider-mode",
            "gemini",
        ],
        http_client=make_stub(),
    )
    assert rc == 0
    payload = json.loads((out / "recording.json").read_text(encoding="utf-8"))
    assert set(payload["media"]) == {"ja", "en"}
    assert payload["slides"]["documents"] == {"ja": "slides-ja.pdf"}
    assert payload["slideTimeline"] == []
    assert all(line["slidePage"] >= 1 for line in payload["lines"])
    assert len(gemini) == 2
