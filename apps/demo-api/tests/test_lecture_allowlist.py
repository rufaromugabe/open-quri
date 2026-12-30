import hashlib
import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from src.config import AgentSettings
from src.infrastructure.index_db import connect_index
from src.infrastructure.lecture_allowlist import parse_lecture_allowlist
from src.infrastructure.retrieval.sqlite_retriever import SqliteKeywordRetriever
from src.main import create_app

from .conftest import FakeChatEngine


@pytest.mark.parametrize(
    "value", ["bad", ":a", "course:", "course:a;course:b", "course:a';DROP", "course:a;"]
)
def test_invalid_allowlist_is_rejected(value: str) -> None:
    with pytest.raises(ValueError):
        parse_lecture_allowlist(value)


def test_allowlist_disabled_by_default(agent_settings: AgentSettings) -> None:
    assert agent_settings.lecture_allowlist == ""
    assert parse_lecture_allowlist("") == {}


@pytest.mark.asyncio
async def test_allowlist_hides_other_lectures_without_changing_index(
    tmp_path: Path, index_path: Path, agent_settings: AgentSettings
) -> None:
    common_id = str(uuid4())
    with sqlite3.connect(index_path) as db:
        db.execute(
            "INSERT INTO lectures(course_slug, slug, title, position) VALUES (?, ?, ?, ?)",
            ("ml-basics", "common", "Common", 0),
        )
        db.execute("ALTER TABLE lectures ADD COLUMN listed INTEGER NOT NULL DEFAULT 1")
        db.execute("UPDATE lectures SET listed = 0 WHERE slug = 'common'")
        db.execute(
            "INSERT INTO materials(id, course_slug, lecture_slug, title, file_name) "
            "VALUES (?, ?, ?, ?, ?)",
            (common_id, "ml-basics", "common", "Common material", "nn.txt"),
        )
        rows = db.execute(
            "SELECT id, course_slug, lecture_slug, file_name FROM materials"
        ).fetchall()
    db.close()
    before = hashlib.sha256(index_path.read_bytes()).hexdigest()
    ids = {(c, lec): (mid, fn) for mid, c, lec, fn in rows}

    recordings = tmp_path / "recordings"
    payload = {
        "sourceLocale": "ja",
        "availableLocales": ["ja"],
        "duration": 10,
        "media": {"ja": {"videoUrl": "original.mp4"}},
        "lines": [],
        "slideTimeline": [],
        "slides": {"materialId": "", "documents": {}},
    }
    for course, lecture in [("ml-basics", "nn"), ("ml-basics", "cv"), ("stats", "prob")]:
        d = recordings / course / lecture
        d.mkdir(parents=True)
        (d / "recording.json").write_text(json.dumps(payload))
        (d / "original.mp4").write_bytes(b"video")

    settings = agent_settings.model_copy(
        update={"lecture_allowlist": "ml-basics:nn", "recordings_dir": str(recordings)}
    )
    conn = connect_index(index_path)
    try:
        app = create_app(settings, chat_engine=FakeChatEngine(), index_conn=conn)  # type: ignore[arg-type]
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            courses = (await client.get("/v1/users/me/courses")).json()
            listing = {c["slug"]: [lec["slug"] for lec in c["lectures"]] for c in courses}
            assert listing == {"ml-basics": ["nn"], "stats": ["prob"]}

            base = "/v1/courses/ml-basics/lectures/"
            assert [lec["slug"] for lec in (await client.get(base.rstrip("/"))).json()] == ["nn"]
            for suffix in ["", "/materials", "/recording"]:
                assert (await client.get(base + "nn" + suffix)).status_code == 200
                assert (await client.get(base + "cv" + suffix)).status_code == 404
            assert (await client.get(base + "cv/quiz/questions")).status_code == 404

            common = (await client.get("/v1/courses/ml-basics/materials")).json()
            assert [m["id"] for m in common] == [common_id]

            kept, kept_file = ids[("ml-basics", "nn")]
            hidden, hidden_file = ids[("ml-basics", "cv")]
            assert (await client.get(f"/v1/materials/{kept}")).status_code == 200
            assert (await client.get(f"/static/materials/{kept_file}")).status_code == 200
            hidden_response = await client.get(f"/v1/materials/{hidden}")
            assert hidden_response.status_code == 404
            assert hidden_response.json() == {"detail": f"Material not found: {hidden}"}
            assert (await client.get(f"/v1/materials/{hidden.upper()}")).status_code == 404
            assert (await client.get(f"/static/materials/{hidden_file}")).status_code == 404

            assert (
                await client.get("/static/recordings/ml-basics/nn/original.mp4")
            ).status_code == 200
            assert (
                await client.get("/static/recordings/ml-basics/cv/original.mp4")
            ).status_code == 404
            assert (
                await client.get("/v1/courses/stats/lectures/prob/recording")
            ).status_code == 200

            chat = await client.post(
                "/v1/chat",
                json={
                    "request_token": str(uuid4()),
                    "message": "hello",
                    "references": [{"type": "material", "material_id": hidden}],
                },
            )
            assert chat.status_code == 404

        hidden_hits = await SqliteKeywordRetriever(conn).search("畳み込み")
        assert all(str(hit.material_id) != hidden for hit in hidden_hits)
        kept_hits = await SqliteKeywordRetriever(conn).search("gradient")
        assert kept_hits
        assert all(hit.lecture_slug == "nn" for hit in kept_hits)
        assert not await SqliteKeywordRetriever(conn).search("畳み込み")
    finally:
        conn.close()

    assert hashlib.sha256(index_path.read_bytes()).hexdigest() == before
    original = connect_index(index_path)
    try:
        assert (
            original.execute(
                "SELECT count(*) FROM lectures WHERE course_slug='ml-basics' AND slug='cv'"
            ).fetchone()[0]
            == 1
        )
    finally:
        original.close()
