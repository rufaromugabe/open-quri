"""Tests for Quri auto-discovery of Zoom links and slide PDFs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from py_models import LectureRecording
from starlette.testclient import TestClient

from quri_lecture_pipeline.quri_source import (
    QuriClient,
    QuriSourceError,
    discover_lecture_sources,
    is_zoom_recording_url,
)

ZOOM_LINK = "https://example.zoom.us/rec/share/synthetic-share-token"
SLIDE_MAT = "11111111-1111-4111-8111-111111111111"
ZOOM_MAT = "22222222-2222-4222-8222-222222222222"
PDF_BYTES = b"%PDF-1.4\n% synthetic slide fixture\n%%EOF\n"


def _base(material_id: str, title: str, doc_type: str, order: int) -> dict[str, Any]:
    return {
        "id": material_id,
        "title": title,
        "document_type": doc_type,
        "indexing_status": "indexed",
        "revised_at": "2026-04-01T10:00:00+09:00",
        "visible": True,
        "downloadable": True,
        "display_order": order,
    }


def make_quri_stub(*, slide_locales: list[str], with_zoom: bool = True) -> FastAPI:
    """Minimal FastAPI app speaking the OpenQuri student materials contract."""
    app = FastAPI()

    def slide_item() -> dict[str, Any]:
        item = _base(SLIDE_MAT, "Lecture slides", "file", 1)
        item.update(
            file_type="pdf",
            external_url=None,
            document={"id": f"{SLIDE_MAT}-ja", "locale": "ja", "title": "Lecture slides"},
        )
        return item

    @app.get("/v1/courses/{course}/lectures/{lecture}/materials")
    def list_materials(course: str, lecture: str) -> list[dict[str, Any]]:
        if (course, lecture) != ("demo-course", "lecture-01"):
            raise HTTPException(status_code=404, detail="Lecture not found")
        items: list[dict[str, Any]] = []
        if with_zoom:
            zoom = _base(ZOOM_MAT, "Recording", "link", 0)
            zoom.update(file_type=None, external_url=ZOOM_LINK)
            items.append(zoom)
        items.append(slide_item())
        return items

    @app.get("/v1/materials/{material_id}")
    def get_material(material_id: str) -> dict[str, Any]:
        if material_id == ZOOM_MAT and with_zoom:
            detail = _base(ZOOM_MAT, "Recording", "link", 0)
            detail.update(source_uri=ZOOM_LINK, content_url=ZOOM_LINK, file_type=None)
            return detail
        if material_id == SLIDE_MAT:
            detail = slide_item()
            detail.update(
                source_uri="s3://materials/slides-ja.pdf",
                content_url="http://testserver/static/materials/slides-ja.pdf",
                course_slug="demo-course",
                lecture_slug="lecture-01",
            )
            return detail
        raise HTTPException(status_code=404, detail="Material not found")

    @app.get("/v1/documents/{document_id}")
    def get_document(document_id: str) -> dict[str, Any]:
        prefix = f"{SLIDE_MAT}-"
        locale = document_id[len(prefix) :] if document_id.startswith(prefix) else ""
        if locale not in slide_locales:
            raise HTTPException(status_code=404, detail="document_not_found")
        return {
            "id": document_id,
            "material_id": SLIDE_MAT,
            "locale": locale,
            "title": "Lecture slides",
            "document_type": "file",
            "indexing_status": "indexed",
            "revised_at": "2026-04-01T10:00:00+09:00",
            "downloadable": True,
            "file_type": "pdf",
            "content_url": f"http://testserver/static/materials/slides-{locale}.pdf",
        }

    @app.get("/static/materials/{name}")
    def static_pdf(name: str) -> Response:  # noqa: ARG001
        return Response(PDF_BYTES, media_type="application/pdf")

    return app


def _client(app: FastAPI) -> QuriClient:
    return QuriClient("http://testserver", client=TestClient(app))


def test_discovers_zoom_link_primary_ja_pdf_and_localized_slides() -> None:
    sources = discover_lecture_sources(
        _client(make_quri_stub(slide_locales=["ja", "en", "ar"])),
        "demo-course",
        "lecture-01",
        source_locale="ja",
        locales=["en", "es", "ar"],
    )
    assert sources.zoom_url == ZOOM_LINK
    assert sources.slide_material_id == SLIDE_MAT
    docs = sources.recording_slide_documents()
    assert docs["ja"] == f"{SLIDE_MAT}-ja"
    assert docs["en"] == f"{SLIDE_MAT}-en"
    assert docs["ar"] == f"{SLIDE_MAT}-ar"
    assert "es" not in docs
    assert sources.primary_slides is not None
    assert sources.primary_slides.content_url == "http://testserver/static/materials/slides-ja.pdf"


def test_falls_back_when_only_ja_slides_exist() -> None:
    sources = discover_lecture_sources(
        _client(make_quri_stub(slide_locales=["ja"])),
        "demo-course",
        "lecture-01",
        locales=["en", "es", "fr", "ar", "hi"],
    )
    assert sources.recording_slide_documents() == {"ja": f"{SLIDE_MAT}-ja"}


def test_clear_error_when_no_zoom_link() -> None:
    with pytest.raises(QuriSourceError, match="No Zoom recording link"):
        discover_lecture_sources(
            _client(make_quri_stub(slide_locales=["ja"], with_zoom=False)),
            "demo-course",
            "lecture-01",
        )


def test_zoom_url_detection() -> None:
    assert is_zoom_recording_url(ZOOM_LINK)
    assert is_zoom_recording_url("https://zoom.us/rec/play/abc")
    assert not is_zoom_recording_url("https://example.zoom.us/j/123456")
    assert not is_zoom_recording_url("https://example.com/rec/share/abc")


def test_ingest_quri_mock_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVIDER_MODE", "mock")
    stub = TestClient(make_quri_stub(slide_locales=["ja", "en"]))
    out = tmp_path / "bundle"
    rc = main_with_client(stub, out)
    assert rc == 0
    payload = json.loads((out / "recording.json").read_text(encoding="utf-8"))
    recording = LectureRecording.model_validate(payload)
    assert recording.sourceLocale == "ja"
    assert recording.availableLocales == ["ja", "en", "es", "fr", "ar", "hi"]
    assert recording.slides is not None
    assert recording.slides.materialId == SLIDE_MAT
    assert recording.slides.documents["ja"] == f"{SLIDE_MAT}-ja"
    assert recording.slides.documents["en"] == f"{SLIDE_MAT}-en"
    assert (out / "slides-ja.pdf").read_bytes() == PDF_BYTES
    assert ZOOM_LINK not in (out / "sources.json").read_text(encoding="utf-8")


def main_with_client(stub: TestClient, out: Path) -> int:
    from quri_lecture_pipeline.cli import ingest_quri

    return ingest_quri(
        [
            "--quri-api-base",
            "http://testserver",
            "--course",
            "demo-course",
            "--lecture",
            "lecture-01",
            "--source-locale",
            "ja",
            "--target-lang",
            "en,es,fr,ar,hi",
            "--out",
            str(out),
        ],
        http_client=stub,
    )


def test_ingest_quri_reports_missing_zoom(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    from quri_lecture_pipeline.cli import ingest_quri

    stub = TestClient(make_quri_stub(slide_locales=["ja"], with_zoom=False))
    rc = ingest_quri(
        [
            "--quri-api-base",
            "http://testserver",
            "--course",
            "demo-course",
            "--lecture",
            "lecture-01",
            "--out",
            str(tmp_path / "bundle"),
        ],
        http_client=stub,
    )
    assert rc == 1
    assert "No Zoom recording link" in capsys.readouterr().err
