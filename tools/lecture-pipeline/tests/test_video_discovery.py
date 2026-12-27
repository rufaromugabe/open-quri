"""Tests for Quri auto-discovery of YouTube, Vimeo, and direct video links alongside Zoom."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from starlette.testclient import TestClient

from quri_lecture_pipeline.cli import ingest_quri
from quri_lecture_pipeline.quri_source import QuriClient, QuriSourceError, discover_lecture_sources

ZOOM_LINK = "https://example.zoom.us/rec/share/synthetic-share-token"
YT_LINK = "https://www.youtube.com/watch?v=synthetic123"
VIMEO_LINK = "https://vimeo.com/123456789"
DIRECT_LINK = "https://cdn.example.org/lectures/lecture01.mp4"
COURSE_LINK = "https://example.org/course/syllabus"


def _item(material_id: str, title: str, doc_type: str, order: int, **extra: Any) -> dict[str, Any]:
    return {
        "id": material_id,
        "title": title,
        "document_type": doc_type,
        "display_order": order,
        **extra,
    }


def make_stub(links: list[str]) -> FastAPI:
    app = FastAPI()
    ids = {f"link-{i}": url for i, url in enumerate(links)}

    @app.get("/v1/courses/{course}/lectures/{lecture}/materials")
    def list_materials(course: str, lecture: str) -> list[dict[str, Any]]:  # noqa: ARG001
        items = [
            _item(mid, "Recording", "link", i, external_url=url)
            for i, (mid, url) in enumerate(ids.items())
        ]
        items.append(
            _item(
                "slides",
                "Lecture slides",
                "file",
                9,
                file_type="pdf",
                document={"id": "slides-ja", "locale": "ja"},
            )
        )
        return items

    @app.get("/v1/materials/{material_id}")
    def get_material(material_id: str) -> dict[str, Any]:
        if material_id in ids:
            return _item(material_id, "Recording", "link", 0, source_uri=ids[material_id])
        if material_id == "slides":
            return _item(
                "slides",
                "Lecture slides",
                "file",
                9,
                file_type="pdf",
                content_url="http://testserver/slides-ja.pdf",
                document={"id": "slides-ja", "locale": "ja"},
            )
        raise HTTPException(status_code=404)

    @app.get("/v1/documents/{document_id}")
    def get_document(document_id: str) -> dict[str, Any]:  # noqa: ARG001
        raise HTTPException(status_code=404)

    return app


def _discover(links: list[str]):
    client = QuriClient("http://testserver", client=TestClient(make_stub(links)))
    return discover_lecture_sources(client, "c", "l", source_locale="ja")


@pytest.mark.parametrize(
    ("link", "provider"),
    [
        (YT_LINK, "youtube"),
        ("https://youtu.be/synthetic123", "youtube"),
        (VIMEO_LINK, "vimeo"),
        (DIRECT_LINK, "direct"),
        (ZOOM_LINK, "zoom"),
    ],
)
def test_discovers_video_links(link: str, provider: str) -> None:
    sources = _discover([COURSE_LINK, link])
    assert sources.video_url == link
    assert sources.video_provider == provider
    assert sources.slide_material_id == "slides"
    if provider == "zoom":
        assert sources.zoom_url == link
    else:
        assert sources.zoom_url is None


def test_prefers_zoom_when_other_video_links_exist() -> None:
    sources = _discover([YT_LINK, DIRECT_LINK, ZOOM_LINK, VIMEO_LINK])
    assert sources.video_url == ZOOM_LINK
    assert sources.video_provider == "zoom"
    assert sources.zoom_material_id == "link-2"


def test_plain_links_are_not_videos() -> None:
    with pytest.raises(QuriSourceError, match="No Zoom recording link or other video link"):
        _discover([COURSE_LINK])


def _ingest(links: list[str], out: Path, *extra: str) -> int:
    return ingest_quri(
        [
            "--quri-api-base",
            "http://testserver",
            "--course",
            "c",
            "--lecture",
            "l",
            "--out",
            str(out),
            *extra,
        ],
        http_client=TestClient(make_stub(links)),
    )


def test_discover_only_prints_provider_json(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert _ingest([YT_LINK], tmp_path / "b", "--discover-only") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["video_provider"] == "youtube"
    assert payload["source_type"] == "youtube"
    assert payload["video_url"] == YT_LINK
    assert payload["videoMaterialId"] == "link-0"


def test_ingest_mock_records_provider_in_sources_json(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PROVIDER_MODE", "mock")
    out = tmp_path / "b"
    assert _ingest([VIMEO_LINK], out) == 0
    sources = json.loads((out / "sources.json").read_text(encoding="utf-8"))
    assert sources["video_provider"] == "vimeo"
    assert sources["source_type"] == "vimeo"


def test_ingest_video_url_override_without_discovered_link(
    tmp_path: Path, monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("PROVIDER_MODE", "mock")
    out = tmp_path / "b"
    assert _ingest([COURSE_LINK], out, "--video-url", DIRECT_LINK, "--discover-only") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["video_provider"] == "direct"
    assert payload["video_url"] == DIRECT_LINK


def test_ingest_download_video_flag_in_mock(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PROVIDER_MODE", "mock")
    seen: list[str] = []

    def fake_video(url, dest, *, password=None, stem="source-video", **_kwargs):  # noqa: ARG001
        seen.append(url)
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / f"{stem}.mp4"
        path.write_bytes(b"mp4")
        return path

    monkeypatch.setattr("quri_lecture_pipeline.cli.download_video_url", fake_video)
    out = tmp_path / "b"
    assert _ingest([YT_LINK], out, "--download-video") == 0
    assert seen == [YT_LINK]
    assert (out / "original-ja.mp4").is_file()
