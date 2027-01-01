"""講義録画エンドポイント GET /v1/courses/{course_slug}/lectures/{lecture_slug}/recording のテスト"""

import json
import sqlite3
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from src.config import AgentSettings
from src.main import create_app


class _DummyEngine:
    async def stream(self, *_args: object, **_kwargs: object):  # pragma: no cover
        yield


def _sample_recording_payload() -> dict:
    return {
        "sourceLocale": "ja",
        "availableLocales": ["ja", "en", "es", "fr", "ar", "hi"],
        "duration": 90.0,
        "media": {
            "ja": {
                "videoUrl": "original-ja.mp4",
                "audioLabel": "日本語（オリジナル）",
                "machineTranslated": False,
            },
            "en": {
                "videoUrl": "dubbed-en.mp4",
                "audioLabel": "English (Dubbed)",
                "machineTranslated": True,
            },
            "es": {
                "videoUrl": "/demo-recording/dubbed-es.mp4",
                "audioLabel": "Español",
                "machineTranslated": True,
            },
        },
        "slides": {
            "materialId": "mat-1",
            "documents": {"ja": "doc-ja", "en": "doc-en"},
        },
        "lines": [
            {
                "idx": 0,
                "start": 0.0,
                "end": 8.5,
                "speaker": "Instructor",
                "text": {
                    "ja": "今日は検索拡張生成の基礎を学びます。",
                    "en": "Today we will learn the fundamentals of retrieval-augmented generation.",
                    "es": "Hoy aprenderemos los fundamentos de la generación aumentada por recuperación.",
                    "fr": "Aujourd'hui, nous allons apprendre les bases de la génération augmentée par récupération.",
                    "ar": "اليوم سنتعلم أساسيات التوليد المعزز بالاسترجاع.",
                    "hi": "आज हम रिट्रीवल-ऑगमेंटेड जनरेशन की मूल बातें सीखेंगे।",
                },
                "slidePage": 1,
                "machineTranslatedLocales": ["en", "es", "fr", "ar", "hi"],
            }
        ],
        "slideTimeline": [{"start": 0.0, "end": 90.0, "page": 1}],
    }


@pytest.mark.asyncio
async def test_get_recording_returns_locale_agnostic_bundle_and_serves_static(
    tmp_path: Path,
    index_conn: sqlite3.Connection,
) -> None:
    recordings_dir = tmp_path / "recordings"
    lec_dir = recordings_dir / "ml-basics" / "nn"
    lec_dir.mkdir(parents=True)
    (lec_dir / "recording.json").write_text(
        json.dumps(_sample_recording_payload(), ensure_ascii=False),
        encoding="utf-8",
    )
    (lec_dir / "hls").mkdir()
    (lec_dir / "hls" / "ja.m3u8").write_text("#EXTM3U\n", encoding="utf-8")

    settings = AgentSettings(
        openai_api_key="test-key",
        answer_agent_model_name="gpt-5.6-luna",
        chat_db_path=str(tmp_path / "chat.sqlite"),
        recordings_dir=str(recordings_dir),
        public_base_url="http://localhost:8001",
    )
    app = create_app(settings, chat_engine=_DummyEngine(), index_conn=index_conn)  # type: ignore[arg-type]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        res = await client.get("/v1/courses/ml-basics/lectures/nn/recording")
        assert res.status_code == 200
        body = res.json()
        assert body["sourceLocale"] == "ja"
        assert body["availableLocales"] == ["ja", "en", "es", "fr", "ar", "hi"]
        assert body["media"]["ja"]["videoUrl"] == (
            "http://localhost:8001/static/recordings/ml-basics/nn/hls/ja.m3u8"
        )
        assert body["media"]["en"]["videoUrl"] == (
            "http://localhost:8001/static/recordings/ml-basics/nn/hls/en.m3u8"
        )
        assert body["media"]["es"]["videoUrl"] == "/demo-recording/hls/es.m3u8"
        assert body["lines"][0]["text"]["ar"].startswith("اليوم")

        static_res = await client.get("/static/recordings/ml-basics/nn/hls/ja.m3u8")
        assert static_res.status_code == 200
        assert static_res.text == "#EXTM3U\n"


@pytest.mark.asyncio
async def test_get_recording_returns_404_when_missing_or_invalid_slug(
    tmp_path: Path,
    index_conn: sqlite3.Connection,
) -> None:
    settings = AgentSettings(
        openai_api_key="test-key",
        answer_agent_model_name="gpt-5.6-luna",
        chat_db_path=str(tmp_path / "chat.sqlite"),
        recordings_dir=str(tmp_path / "recordings"),
    )
    app = create_app(settings, chat_engine=_DummyEngine(), index_conn=index_conn)  # type: ignore[arg-type]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        missing = await client.get("/v1/courses/ml-basics/lectures/missing/recording")
        assert missing.status_code == 404

        traversal = await client.get("/v1/courses/..%2Fsecret/lectures/nn/recording")
        assert traversal.status_code == 404
