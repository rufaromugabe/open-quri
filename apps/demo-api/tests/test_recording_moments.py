"""Timed recording transcripts in search, and citations that point at one transcript line."""

import json
import sqlite3
from pathlib import Path

from quri_chat_core.domain.value_objects.source_document import SourceDocument

from src.infrastructure.index_db import EmbeddingModel, create_index_schema
from src.infrastructure.recording_citations import (
    choose_line,
    choose_range,
    merge_adjacent_moments,
    passage_lines,
    rewrite_recording_citation,
)
from src.infrastructure.recording_index import (
    Line,
    format_time_range,
    format_timestamp,
    group_passages,
    sync_recording_index,
)
from src.infrastructure.retrieval.sqlite_retriever import (
    SqliteKeywordRetriever,
    SqliteVectorRetriever,
)

MODEL = EmbeddingModel(name="fake", dimensions=8)


class FakeEmbedder:
    model = MODEL
    calls = 0

    async def embed(self, text: str) -> list[float]:
        return self._vec(text)

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        FakeEmbedder.calls += len(texts)
        return [self._vec(t) for t in texts]

    @staticmethod
    def _vec(text: str) -> list[float]:
        v = [0.0] * 8
        for i, ch in enumerate(text):
            v[(ord(ch) + i) % 8] += 1.0
        return v


def _write_recording(root: Path, course: str, lecture: str, lines: list[dict]) -> None:
    d = root / course / lecture
    d.mkdir(parents=True)
    (d / "recording.json").write_text(
        json.dumps({"sourceLocale": "ja", "duration": 600, "lines": lines}), encoding="utf-8"
    )


def _lines() -> list[dict]:
    texts = [
        (0, "今日は惑星の話をします", "Today we talk about planets."),
        (12, "木星は一番大きな惑星です", "Jupiter is the largest planet."),
        (25, "木星には大きな赤い嵐があります", "Jupiter has a big red storm."),
        (38, "次は土星の輪についてです", "Next, the rings of Saturn."),
        (50, "土星の輪は氷のかけらでできています", "Saturn's rings are made of pieces of ice."),
        (64, "宿題は金曜日までです", "Homework is due on Friday."),
        (80, "質問はありますか", "Any questions?"),
    ]
    return [
        {
            "idx": i,
            "start": float(s),
            "end": float(s + 10),
            "text": {"ja": ja, "en": en},
        }
        for i, (s, ja, en) in enumerate(texts)
    ]


def _make_index(path: Path) -> None:
    conn = sqlite3.connect(path)
    create_index_schema(conn, embedding_model=MODEL)
    conn.execute("INSERT INTO courses (slug, title) VALUES ('astro', 'Astronomy')")
    conn.execute(
        "INSERT INTO lectures (course_slug, slug, title) VALUES ('astro', 'lecture-01', 'Lecture 1 | Planets')"
    )
    conn.execute(
        "INSERT INTO materials (id, course_slug, lecture_slug, title, file_name, visible) "
        "VALUES ('11111111-1111-4111-8111-111111111111', 'astro', 'lecture-01', '第一回 音声書き起こし', 'old.pdf', 0)"
    )
    conn.execute(
        "INSERT INTO blocks (id, material_id, block_number, content) VALUES "
        "('22222222-2222-4222-8222-222222222222', '11111111-1111-4111-8111-111111111111', 1, '土星の輪は氷のかけらでできています')"
    )
    conn.execute(
        "INSERT INTO chunks (block_id, chunk_idx, chunk_text, embedding) VALUES "
        "('22222222-2222-4222-8222-222222222222', 1, '土星の輪', ?)",
        (b"\x00" * 32,),
    )
    conn.commit()
    conn.close()


def test_passages_are_about_half_a_minute_and_keep_line_times() -> None:
    lines = [Line(i, float(i * 10), float(i * 10 + 9), {"ja": f"line {i}"}) for i in range(20)]
    passages = group_passages(lines)
    assert sum(len(p.lines) for p in passages) == 20
    for p in passages:
        assert p.end - p.start <= 75
    assert format_timestamp(1692.84) == "28:12"
    assert format_timestamp(3723) == "1:02:03"


async def test_recording_passages_are_searchable_and_replace_untimed_transcript(
    tmp_path: Path,
) -> None:
    index = tmp_path / "index.sqlite"
    _make_index(index)
    recs = tmp_path / "recordings"
    _write_recording(recs, "astro", "lecture-01", _lines())
    summary = await sync_recording_index(index, recs, FakeEmbedder())
    assert summary["updated"] == 1
    embedded = summary["embedded_chunks"]
    assert embedded > 0

    again = await sync_recording_index(index, recs, FakeEmbedder())
    assert again["updated"] == 0
    assert again["embedded_chunks"] == 0

    conn = sqlite3.connect(f"file:{index}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    hits = await SqliteKeywordRetriever(conn).search("土星の輪")
    titles = [h.title for h in hits]
    assert "Lecture 1" in titles
    assert "第一回 音声書き起こし" not in titles
    rec_hit = next(h for h in hits if h.source_uri.startswith("recording://"))
    assert "?t=" in rec_hit.source_uri and "&end=" in rec_hit.source_uri
    stored = passage_lines(conn, str(rec_hit.block_id))
    assert stored and all(line.end >= line.start for line in stored)

    english = await SqliteVectorRetriever(conn, FakeEmbedder()).search("rings of Saturn")
    assert any(h.source_uri.startswith("recording://") for h in english)


async def test_citation_points_at_the_supporting_line_not_the_passage_start(
    tmp_path: Path,
) -> None:
    index = tmp_path / "index.sqlite"
    _make_index(index)
    recs = tmp_path / "recordings"
    _write_recording(recs, "astro", "lecture-01", _lines())
    await sync_recording_index(index, recs, FakeEmbedder())
    conn = sqlite3.connect(f"file:{index}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    block = conn.execute(
        "SELECT b.id, b.material_id, b.content, b.start FROM recording_blocks b "
        "JOIN recording_lines l ON l.block_id = b.id WHERE l.line_idx = 2 LIMIT 1"
    ).fetchone()
    doc = SourceDocument(
        source_type="material",
        media_type="application/octet-stream",
        title="Lecture 1",
        excerpt=block["content"],
        material_id=block["material_id"],
        source_uri="recording://astro/lecture-01",
    )
    cited = rewrite_recording_citation(
        conn,
        doc,
        answer="Jupiter has a big red storm.",
        question="What is special about Jupiter?",
        public_base_url="https://example.test",
    )
    assert cited.document_type == "link"
    assert cited.title == "Lecture 1, 0:25\u20130:35"
    assert (
        cited.source_uri
        == "https://example.test/courses/astro/lectures/lecture-01/recording?t=25.00&end=35.00"
    )
    assert float(block["start"]) != 25.0

    lines = passage_lines(conn, block["id"])
    chosen = choose_line(lines, answer="unrelated", question="zzz")
    assert chosen is not None and chosen.start in {line.start for line in lines}
    assert format_time_range(760.0, 805.0) == "12:40\u201313:25"
    assert format_time_range(760.0, None) == "12:40"


def test_choose_range_merges_adjacent_supporting_lines_and_caps_at_90s() -> None:
    from src.infrastructure.recording_citations import TranscriptLine

    lines = [
        TranscriptLine(0, 100.0, 130.0, {"en": "Jupiter is the largest planet."}),
        TranscriptLine(1, 130.0, 165.0, {"en": "Jupiter has a big red storm."}),
        TranscriptLine(2, 165.0, 210.0, {"en": "Jupiter also has many moons."}),
    ]
    start, end = choose_range(
        lines,
        lines[0],
        answer="Jupiter is the largest planet with a big red storm and many moons.",
        question="Tell me about Jupiter.",
    )
    assert start == 100.0
    assert end == 165.0
    assert end - start <= 90.0


def test_merge_adjacent_moments_combines_nearby_ranges_within_90s_cap() -> None:
    from uuid import uuid4

    def _doc(start: float, end: float, excerpt: str) -> SourceDocument:
        return SourceDocument(
            source_type="material",
            media_type="video/mp4",
            title=f"Lecture 1, {format_time_range(start, end)}",
            excerpt=excerpt,
            material_id=uuid4(),
            document_type="link",
            source_uri=(
                f"https://example.test/courses/astro/lectures/lecture-01/recording"
                f"?t={start:.2f}&end={end:.2f}"
            ),
        )

    merged = merge_adjacent_moments(
        [
            _doc(760.0, 790.0, "First part."),
            _doc(795.0, 805.0, "Second part."),
            _doc(810.0, 880.0, "Too far past 90s cap."),
        ]
    )
    assert len(merged) == 2
    assert merged[0].title == "Lecture 1, 12:40\u201313:25"
    assert merged[0].source_uri.endswith("?t=760.00&end=805.00")
    assert "First part." in merged[0].excerpt and "Second part." in merged[0].excerpt
    assert merged[1].source_uri.endswith("?t=810.00&end=880.00")
