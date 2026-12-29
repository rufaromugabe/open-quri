"""Gemini translation tests with mocked HTTP."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from quri_lecture_pipeline import translate
from quri_lecture_pipeline.translate import TranslationConfig, TranslationError, translate_cues
from quri_lecture_pipeline.vtt import TimedCue

CUES = [TimedCue(i * 2.0, i * 2.0 + 2.0, "Speaker 1", f"line {i}") for i in range(5)]


def _reply(request: httpx.Request, lines: list[str]) -> httpx.Response:
    body = {"candidates": [{"content": {"parts": [{"text": json.dumps(lines)}]}}]}
    return httpx.Response(200, json=body, request=request)


def _count(payload: dict) -> int:
    prompt = payload["contents"][0]["parts"][0]["text"]
    return int(prompt.split("exactly ")[1].split(" ")[0])


@pytest.fixture
def vertex_key(monkeypatch: pytest.MonkeyPatch) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    info = {"client_email": "svc@example.iam", "private_key": pem, "project_id": "proj"}
    monkeypatch.setenv("VERTEX_SA_JSON", json.dumps(info))


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(translate.time, "sleep", lambda _s: None)


def test_ai_studio_batches_and_caches(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("QURI_TRANSLATE_BATCH", "2")
    calls = []

    def post(url, **kwargs):
        calls.append(url)
        assert kwargs["headers"]["x-goog-api-key"] == "test-key"
        assert "key=" not in url
        return _reply(httpx.Request("POST", url), ["hola"] * _count(kwargs["json"]))

    monkeypatch.setattr(translate.httpx, "post", post)
    cfg = TranslationConfig(provider_mode="gemini", cache_dir=tmp_path)
    assert translate_cues(CUES, target_locale="es", config=cfg) == ["hola"] * 5
    assert len(calls) == 3
    assert translate_cues(CUES, target_locale="es", config=cfg) == ["hola"] * 5
    assert len(calls) == 3


@pytest.mark.usefixtures("vertex_key")
def test_falls_back_to_vertex(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    seen = []

    def post(url, **kwargs):
        seen.append(url)
        request = httpx.Request("POST", url)
        if "generativelanguage" in url:
            return httpx.Response(402, request=request)
        if "oauth2" in url:
            return httpx.Response(200, json={"access_token": "tok"}, request=request)
        assert "/projects/proj/locations/global/" in url
        assert kwargs["headers"]["Authorization"] == "Bearer tok"
        return _reply(request, ["ok"] * _count(kwargs["json"]))

    monkeypatch.setattr(translate.httpx, "post", post)
    cfg = TranslationConfig(provider_mode="gemini")
    assert translate_cues(CUES, target_locale="sw", config=cfg) == ["ok"] * 5
    assert len(seen) == 3


def test_length_mismatch_splits_batch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    def post(url, **kwargs):
        n = _count(kwargs["json"])
        return _reply(httpx.Request("POST", url), ["x"] * (n if n <= 2 else n - 1))

    monkeypatch.setattr(translate.httpx, "post", post)
    cfg = TranslationConfig(provider_mode="gemini")
    assert translate_cues(CUES, target_locale="en", config=cfg) == ["x"] * 5


def test_missing_credentials() -> None:
    with pytest.raises(TranslationError, match="GEMINI_API_KEY"):
        translate_cues(CUES, target_locale="en", config=TranslationConfig(provider_mode="gemini"))


def test_fatal_error_does_not_leak_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "secret-value")
    monkeypatch.setattr(
        translate.httpx,
        "post",
        lambda url, **_k: httpx.Response(403, request=httpx.Request("POST", url)),
    )
    with pytest.raises(TranslationError) as err:
        translate_cues(CUES, target_locale="en", config=TranslationConfig(provider_mode="gemini"))
    assert "secret-value" not in str(err.value)
