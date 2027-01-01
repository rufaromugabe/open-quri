"""Signed R2 media URLs for lecture recordings, and the local fallback switch."""

import json
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from src.config import AgentSettings
from src.main import create_app
from src.presentation.rest.media_signing import sign_lecture, signed_media_url

SECRET = "unit-test-secret"


class _DummyEngine:
    async def stream(self, *_args: object, **_kwargs: object):  # pragma: no cover
        yield


def _settings(**extra: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "media_backend": "r2",
        "media_base_url": "https://media.example.test/",
        "media_signing_secret": SECRET,
        "media_url_ttl_seconds": 43200,
    }
    base.update(extra)
    return SimpleNamespace(**base)


def test_signed_url_puts_signature_in_path() -> None:
    local = "https://quri.example/static/recordings/aie-2026/lecture-01/dubbed-en.mp4"
    url = signed_media_url(
        local,
        settings=_settings(),
        course_slug="aie-2026",
        lecture_slug="lecture-01",
        now=1_000_000,
    )
    expires = 1_000_000 + 43200
    sig = sign_lecture(SECRET, expires, "aie-2026", "lecture-01")
    assert url == f"https://media.example.test/s/{expires}/{sig}/aie-2026/lecture-01/dubbed-en.mp4"
    assert "?" not in url
    assert "=" not in sig and "+" not in sig and "/" not in sig


@pytest.mark.parametrize(
    "extra",
    [
        {"media_backend": "local"},
        {"media_signing_secret": ""},
        {"media_base_url": ""},
    ],
)
def test_switch_off_or_missing_config_keeps_local_url(extra: dict) -> None:
    local = "https://quri.example/static/recordings/c/l/original-ja.mp4"
    assert (
        signed_media_url(local, settings=_settings(**extra), course_slug="c", lecture_slug="l")
        == local
    )


def test_external_and_other_paths_are_not_rewritten() -> None:
    assert (
        signed_media_url(
            "/demo-recording/dubbed-es.mp4", settings=_settings(), course_slug="c", lecture_slug="l"
        )
        == "/demo-recording/dubbed-es.mp4"
    )


def _write_recording(tmp_path: Path) -> Path:
    recordings_dir = tmp_path / "recordings"
    lec_dir = recordings_dir / "ml-basics" / "nn"
    lec_dir.mkdir(parents=True)
    (lec_dir / "recording.json").write_text(
        json.dumps(
            {
                "sourceLocale": "ja",
                "availableLocales": ["ja", "en"],
                "duration": 90.0,
                "media": {
                    "ja": {
                        "videoUrl": "original-ja.mp4",
                        "audioLabel": "ja",
                        "machineTranslated": False,
                    },
                    "en": {
                        "videoUrl": "dubbed-en.mp4",
                        "audioLabel": "en",
                        "machineTranslated": True,
                    },
                },
                "slides": {"materialId": "mat-1", "documents": {"ja": "slides-ja.pdf"}},
                "lines": [],
                "slideTimeline": [],
            }
        ),
        encoding="utf-8",
    )
    (lec_dir / "slides-ja.pdf").write_bytes(b"%PDF")
    return recordings_dir


@pytest.mark.asyncio
async def test_recording_endpoint_signs_videos_only_when_r2_enabled(
    tmp_path: Path, index_conn: sqlite3.Connection
) -> None:
    recordings_dir = _write_recording(tmp_path)
    common = {
        "openai_api_key": "test-key",
        "answer_agent_model_name": "gpt-5.6-luna",
        "chat_db_path": str(tmp_path / "chat.sqlite"),
        "recordings_dir": str(recordings_dir),
        "public_base_url": "http://localhost:8001",
    }
    r2 = AgentSettings(
        **common,
        media_backend="r2",
        media_base_url="https://media.example.test",
        media_signing_secret=SECRET,
    )
    app = create_app(r2, chat_engine=_DummyEngine(), index_conn=index_conn)  # type: ignore[arg-type]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        body = (await client.get("/v1/courses/ml-basics/lectures/nn/recording")).json()
    before = int(time.time())
    for locale, name in (("ja", "original-ja.mp4"), ("en", "dubbed-en.mp4")):
        url = body["media"][locale]["videoUrl"]
        parts = url.split("/")
        assert parts[:3] == ["https:", "", "media.example.test"] and parts[3] == "s"
        expires, sig = int(parts[4]), parts[5]
        assert before + 43200 <= expires <= int(time.time()) + 43200
        assert sig == sign_lecture(SECRET, expires, "ml-basics", "nn")
        assert parts[6:] == ["ml-basics", "nn", name]
    # Slides stay on the local server.
    assert body["slides"]["documents"]["ja"].startswith("http://localhost:8001/static/recordings/")

    local = AgentSettings(**common)
    app = create_app(local, chat_engine=_DummyEngine(), index_conn=index_conn)  # type: ignore[arg-type]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        body = (await client.get("/v1/courses/ml-basics/lectures/nn/recording")).json()
    assert (
        body["media"]["ja"]["videoUrl"]
        == "http://localhost:8001/static/recordings/ml-basics/nn/original-ja.mp4"
    )
