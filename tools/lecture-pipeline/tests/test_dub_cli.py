"""Tests for the admin `dub` command and its preflight readiness report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from starlette.testclient import TestClient

from quri_lecture_pipeline.dub import dub

ZOOM_LINK = "https://example.zoom.us/rec/share/synthetic-share-token"
SLIDE_MAT = "11111111-1111-4111-8111-111111111111"
ZOOM_MAT = "22222222-2222-4222-8222-222222222222"
PDF_BYTES = b"%PDF-1.4\n% synthetic slide fixture\n%%EOF\n"


def make_stub(*, with_video: bool = True, with_slides: bool = True) -> TestClient:
    app = FastAPI()
    known = {("demo-course", "lecture-01")}

    @app.get("/v1/courses/{course}")
    def course_detail(course: str) -> dict[str, Any]:
        if course != "demo-course":
            raise HTTPException(status_code=404)
        return {"slug": course, "title": "Demo"}

    @app.get("/v1/courses/{course}/lectures")
    def lectures(course: str) -> list[dict[str, Any]]:
        if course != "demo-course":
            raise HTTPException(status_code=404)
        return [{"slug": "lecture-01", "title": "Lecture 1"}]

    @app.get("/v1/courses/{course}/lectures/{lecture}")
    def lecture_detail(course: str, lecture: str) -> dict[str, Any]:
        if (course, lecture) not in known:
            raise HTTPException(status_code=404)
        return {"slug": lecture, "title": "Lecture 1"}

    @app.get("/me/courses")
    def my_courses() -> list[dict[str, Any]]:
        return [{"slug": "demo-course", "lectures": [{"slug": "lecture-01"}]}]

    @app.get("/v1/courses/{course}/lectures/{lecture}/materials")
    def materials(course: str, lecture: str) -> list[dict[str, Any]]:
        if (course, lecture) not in known:
            raise HTTPException(status_code=404)
        items: list[dict[str, Any]] = []
        if with_video:
            items.append(
                {
                    "id": ZOOM_MAT,
                    "title": "Recording",
                    "document_type": "link",
                    "file_type": None,
                    "external_url": ZOOM_LINK,
                }
            )
        if with_slides:
            items.append(
                {
                    "id": SLIDE_MAT,
                    "title": "Lecture slides",
                    "document_type": "file",
                    "file_type": "pdf",
                    "external_url": None,
                    "document": {"id": f"{SLIDE_MAT}-ja", "locale": "ja", "title": "Slides"},
                }
            )
        return items

    @app.get("/v1/materials/{material_id}")
    def material(material_id: str) -> dict[str, Any]:
        if material_id == ZOOM_MAT and with_video:
            return {
                "id": ZOOM_MAT,
                "title": "Recording",
                "document_type": "link",
                "source_uri": ZOOM_LINK,
                "content_url": ZOOM_LINK,
            }
        if material_id == SLIDE_MAT and with_slides:
            return {
                "id": SLIDE_MAT,
                "title": "Lecture slides",
                "document_type": "file",
                "file_type": "pdf",
                "content_url": "http://testserver/static/materials/slides-ja.pdf",
                "document": {"id": f"{SLIDE_MAT}-ja", "locale": "ja", "title": "Slides"},
            }
        raise HTTPException(status_code=404)

    @app.get("/v1/documents/{document_id}")
    def document(document_id: str) -> dict[str, Any]:
        if document_id == f"{SLIDE_MAT}-ja":
            return {
                "id": document_id,
                "material_id": SLIDE_MAT,
                "locale": "ja",
                "content_url": "http://testserver/static/materials/slides-ja.pdf",
            }
        raise HTTPException(status_code=404)

    @app.get("/static/materials/{name}")
    def static_pdf(name: str) -> Response:  # noqa: ARG001
        return Response(PDF_BYTES, media_type="application/pdf")

    return TestClient(app)


def run(stub, tmp_path: Path, *extra: str, course="demo-course", lecture="lecture-01") -> int:
    return dub(
        [
            "--quri-api-base",
            "http://testserver",
            "--course",
            course,
            "--lecture",
            lecture,
            "--out",
            str(tmp_path / "bundle"),
            *extra,
        ],
        http_client=stub,
    )


@pytest.fixture(autouse=True)
def _mock_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVIDER_MODE", "mock")
    monkeypatch.delenv("QURI_API_BASE", raising=False)


def test_ready_lecture_runs_and_exports(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    rc = run(make_stub(), tmp_path)
    out = capsys.readouterr().out
    assert rc == 0
    assert "[OK]" in out and "Ready to run" in out
    assert (tmp_path / "bundle" / "recording.json").is_file()
    payload = json.loads((tmp_path / "bundle" / "recording.json").read_text())
    assert payload["availableLocales"] == ["ja", "en", "es", "fr", "ar", "hi"]
    assert "recording.json" in out and "/recording" in out


def test_check_dry_run_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    rc = run(make_stub(), tmp_path, "--check")
    out = capsys.readouterr().out
    assert rc == 0
    assert "[OK]" in out and "Ready to run" in out
    assert not (tmp_path / "bundle").exists()


def test_missing_lecture_explains_how_to_add(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    rc = run(make_stub(), tmp_path, lecture="lecture-99")
    out = capsys.readouterr().out
    assert rc == 1
    assert "[MISSING] Lecture lookup" in out
    assert "manifest.json" in out and "build_index.py" in out
    assert "lecture-01" in out  # available lectures listed
    assert "Cannot run yet" in out
    assert not (tmp_path / "bundle").exists()


def test_missing_course_explains_how_to_add(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    rc = run(make_stub(), tmp_path, "--check", course="nope")
    out = capsys.readouterr().out
    assert rc == 1
    assert "Course 'nope' was not found" in out
    assert "demo-course" in out
    assert "manifest.json" in out


def test_missing_video_link(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    rc = run(make_stub(with_video=False), tmp_path)
    out = capsys.readouterr().out
    assert rc == 1
    assert "[MISSING] Video link" in out
    assert "--video" in out and "--video-url" in out
    assert not (tmp_path / "bundle" / "recording.json").exists()


def test_video_override_satisfies_missing_link(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    video = tmp_path / "lecture.mp4"
    video.write_bytes(b"not-a-real-video")
    rc = run(make_stub(with_video=False), tmp_path, "--check", "--video", str(video))
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "[OK]      Video link" in out


def test_missing_slides_warns_but_runs(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    rc = run(make_stub(with_slides=False), tmp_path)
    out = capsys.readouterr().out
    assert rc == 0
    assert "[WARN]    Slide PDF" in out and "--slides-pdf" in out
    assert "Ready to run (1 warning(s))" in out or "warning(s)" in out
    assert (tmp_path / "bundle" / "recording.json").is_file()


def test_unreachable_api(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    rc = dub(
        ["--course", "demo-course", "--lecture", "lecture-01", "--out", str(tmp_path / "b")],
        http_client=client,
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "[MISSING] Quri API" in out
    assert "pnpm dev" in out and "--quri-api-base" in out


def test_gemini_without_key_or_transcript(
    tmp_path: Path, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    rc = run(make_stub(), tmp_path, "--check", "--provider-mode", "gemini")
    out = capsys.readouterr().out
    assert rc == 1
    assert "GEMINI_API_KEY" in out
