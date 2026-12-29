"""Preflight checks for the live dubbing pipeline."""

from __future__ import annotations

import pytest

from quri_lecture_pipeline import gpu_client
from quri_lecture_pipeline.dub import MISSING, OK, WARN, _live_checks, build_dub_parser


def _args(*extra: str):
    return build_dub_parser().parse_args(["--course", "c", "--lecture", "l", *extra])


def _by_label(checks) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for check in checks:
        out.setdefault(check.label, []).append(check.status)
    return out


def _fake_gpu(monkeypatch: pytest.MonkeyPatch, health: dict) -> None:
    monkeypatch.setenv("QURI_GPU_ENDPOINT", "https://gpu.test")
    monkeypatch.setenv("QURI_GPU_TOKEN", "x" * 32)
    monkeypatch.setattr(gpu_client.GpuClient, "health", lambda _self: health)


def test_missing_everything_is_reported() -> None:
    labels = _by_label(_live_checks(_args(), ["en"]))
    assert labels["Provider"] == [MISSING]
    assert labels["GPU (ASR + TTS)"] == [MISSING]
    assert labels["GPU token"] == [MISSING]
    assert labels["Transcript"] == [MISSING]
    assert labels["HF token"] == [MISSING]


def test_ready_live_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    _fake_gpu(monkeypatch, {"app": "quri-lecture-gpu", "hf_token": True, "tts_languages": ["en"]})
    labels = _by_label(_live_checks(_args(), ["en", "fr"]))
    assert labels["Provider"] == [OK]
    assert labels["GPU (ASR + TTS)"] == [OK]
    assert labels["Transcript"] == [OK]
    assert labels["HF token"] == [OK]
    assert labels["Voice"] == [WARN, OK]


def test_missing_remote_hf_token(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_gpu(monkeypatch, {"hf_token": False, "tts_languages": ["en"]})
    assert _by_label(_live_checks(_args(), ["en"]))["HF token"] == [MISSING]


def test_missing_ffmpeg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("quri_lecture_pipeline.dub.shutil.which", lambda _name: None)
    assert _by_label(_live_checks(_args(), ["en"]))["ffmpeg"] == [MISSING]


def test_vertex_only_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERTEX_SA_JSON", "{}")
    assert _by_label(_live_checks(_args(), ["en"]))["Provider"] == [OK]
