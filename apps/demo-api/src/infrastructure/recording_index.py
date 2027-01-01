"""Timed lecture-recording transcripts in the search index.

Each recording under RECORDINGS_DIR/<course>/<lecture>/recording.json is split into
passages of roughly 30-60 seconds. A passage is stored like a material block, but in
its own tables (recording_*), so the lecture's material list never shows it. Every
line keeps its start and end time on the recording timeline, which lets a citation
point at the exact line that supports an answer.

Re-indexing embeds only passages whose text changed; unchanged passages keep their
stored embeddings.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import uuid
from array import array
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.infrastructure.chunking import chunk_text
from src.infrastructure.embeddings import Embedder

logger = logging.getLogger(__name__)

RECORDING_URI_PREFIX = "recording://"
_NAMESPACE = uuid.UUID("6f1d2c3e-8a4b-4f5e-9c7d-2b1a0e9f8d7c")
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

PASSAGE_MIN_SECONDS = 30.0
PASSAGE_MAX_SECONDS = 60.0
_EMBED_BATCH_SIZE = 32

_DDL = """
CREATE TABLE IF NOT EXISTS recording_materials (
    id           TEXT PRIMARY KEY,
    course_slug  TEXT NOT NULL,
    lecture_slug TEXT NOT NULL,
    title        TEXT NOT NULL,
    label        TEXT NOT NULL,
    source_hash  TEXT NOT NULL,
    UNIQUE (course_slug, lecture_slug)
);
CREATE TABLE IF NOT EXISTS recording_blocks (
    id           TEXT PRIMARY KEY,
    material_id  TEXT NOT NULL REFERENCES recording_materials(id),
    block_number INTEGER NOT NULL,
    content      TEXT NOT NULL,
    start        REAL NOT NULL,
    end          REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS recording_blocks_material_idx ON recording_blocks(material_id);
CREATE TABLE IF NOT EXISTS recording_lines (
    block_id  TEXT NOT NULL REFERENCES recording_blocks(id),
    line_idx  INTEGER NOT NULL,
    start     REAL NOT NULL,
    end       REAL NOT NULL,
    texts     TEXT NOT NULL,
    PRIMARY KEY (block_id, line_idx)
);
CREATE TABLE IF NOT EXISTS recording_chunks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    block_id   TEXT NOT NULL REFERENCES recording_blocks(id),
    chunk_idx  INTEGER NOT NULL,
    chunk_text TEXT NOT NULL,
    text_hash  TEXT NOT NULL,
    embedding  BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS recording_chunks_block_idx ON recording_chunks(block_id);
CREATE INDEX IF NOT EXISTS recording_chunks_hash_idx ON recording_chunks(text_hash);
"""


def ensure_recording_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(_DDL)


def recording_tables_exist(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'recording_blocks'"
    ).fetchone()
    return row is not None


def format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_time_range(start: float, end: float | None = None) -> str:
    start_str = format_timestamp(start)
    if end is None or end <= start + 0.5:
        return start_str
    end_str = format_timestamp(end)
    if end_str == start_str:
        return start_str
    return f"{start_str}\u2013{end_str}"


def lecture_label(lecture_slug: str, lecture_title: str | None) -> str:
    """Short name for citations, e.g. 'Lecture 1' or 'Unit 1-4'."""
    if lecture_title:
        head = lecture_title.split("|")[0].split(":")[0].strip()
        if head:
            return head
    m = re.fullmatch(r"lecture-0*(\d+)", lecture_slug)
    if m:
        return f"Lecture {int(m.group(1))}"
    return lecture_slug


@dataclass
class Line:
    idx: int
    start: float
    end: float
    texts: dict[str, str]


@dataclass
class Passage:
    number: int
    lines: list[Line] = field(default_factory=list)

    @property
    def start(self) -> float:
        return self.lines[0].start

    @property
    def end(self) -> float:
        return max(line.end for line in self.lines)


def _line_texts(raw: Any, source_locale: str) -> dict[str, str]:
    if isinstance(raw, str):
        return {source_locale: raw.strip()} if raw.strip() else {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): v.strip() for k, v in raw.items() if isinstance(v, str) and v.strip()}


def load_recording_lines(recording_file: Path) -> tuple[list[Line], str]:
    payload = json.loads(recording_file.read_text(encoding="utf-8"))
    source_locale = str(payload.get("sourceLocale") or "ja")
    lines: list[Line] = []
    for raw in payload.get("lines") or []:
        if not isinstance(raw, dict):
            continue
        try:
            start = float(raw["start"])
            end = float(raw.get("end", start))
        except (KeyError, TypeError, ValueError):
            continue
        texts = _line_texts(raw.get("text"), source_locale)
        if not texts:
            continue
        lines.append(Line(idx=int(raw.get("idx", len(lines))), start=start, end=end, texts=texts))
    lines.sort(key=lambda line: (line.start, line.idx))
    return lines, source_locale


def group_passages(lines: list[Line]) -> list[Passage]:
    """Group consecutive lines into passages of about 30-60 seconds."""
    passages: list[Passage] = []
    current: list[Line] = []
    for line in lines:
        if current:
            span_now = max(item.end for item in current) - current[0].start
            span_added = max(line.end, max(item.end for item in current)) - current[0].start
            if span_now >= PASSAGE_MIN_SECONDS and (
                span_added > PASSAGE_MAX_SECONDS or span_now >= 45.0
            ):
                passages.append(Passage(len(passages) + 1, current))
                current = []
        current.append(line)
    if current:
        # A short tail joins the previous passage when that stays near a minute.
        if passages:
            prev = passages[-1]
            tail = max(item.end for item in current) - current[0].start
            merged = max(prev.end, max(item.end for item in current)) - prev.start
            if tail < PASSAGE_MIN_SECONDS / 2 and merged <= PASSAGE_MAX_SECONDS + 15:
                prev.lines.extend(current)
                return passages
        passages.append(Passage(len(passages) + 1, current))
    return passages


def _locale_order(source_locale: str, texts: dict[str, str]) -> list[str]:
    order = [source_locale, "en"]
    order += sorted(k for k in texts if k not in order)
    return [k for k in dict.fromkeys(order) if k in texts]


def passage_content(passage: Passage, source_locale: str, label: str) -> str:
    """Text shown to the answer model: each line with its own time on the recording."""
    out = [
        f"[Lecture recording transcript: {label}, "
        f"{format_timestamp(passage.start)}-{format_timestamp(passage.end)}]"
    ]
    for line in passage.lines:
        parts = []
        seen: set[str] = set()
        for locale in _locale_order(source_locale, line.texts):
            text = line.texts[locale]
            if text in seen:
                continue
            seen.add(text)
            parts.append(text)
        out.append(f"[{format_timestamp(line.start)}] " + " / ".join(parts))
    return "\n".join(out)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _blob(embedding: list[float]) -> bytes:
    return array("f", embedding).tobytes()


def recording_material_id(course_slug: str, lecture_slug: str) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, f"recording:{course_slug}/{lecture_slug}")


def recording_block_id(course_slug: str, lecture_slug: str, number: int) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, f"recording:{course_slug}/{lecture_slug}#{number}")


def discover_recordings(recordings_dir: Path) -> list[tuple[str, str, Path]]:
    found: list[tuple[str, str, Path]] = []
    if not recordings_dir.is_dir():
        return found
    for course_dir in sorted(recordings_dir.iterdir()):
        if not course_dir.is_dir() or not _SLUG_RE.fullmatch(course_dir.name):
            continue
        for lecture_dir in sorted(course_dir.iterdir()):
            rec = lecture_dir / "recording.json"
            if lecture_dir.is_dir() and _SLUG_RE.fullmatch(lecture_dir.name) and rec.is_file():
                found.append((course_dir.name, lecture_dir.name, rec))
    return found


def _lecture_title(conn: sqlite3.Connection, course: str, lecture: str) -> str | None:
    try:
        row = conn.execute(
            "SELECT title FROM main.lectures WHERE course_slug = ? AND slug = ?",
            (course, lecture),
        ).fetchone()
    except sqlite3.DatabaseError:
        return None
    return str(row[0]) if row else None


def _lecture_in_catalog(conn: sqlite3.Connection, course: str, lecture: str) -> bool:
    try:
        row = conn.execute(
            "SELECT 1 FROM main.lectures WHERE course_slug = ? AND slug = ?", (course, lecture)
        ).fetchone()
    except sqlite3.DatabaseError:
        return True
    return row is not None


def _delete_recording(conn: sqlite3.Connection, material_id: str) -> None:
    blocks = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM recording_blocks WHERE material_id = ?", (material_id,)
        )
    ]
    for block_id in blocks:
        conn.execute("DELETE FROM recording_chunks WHERE block_id = ?", (block_id,))
        conn.execute("DELETE FROM recording_lines WHERE block_id = ?", (block_id,))
    conn.execute("DELETE FROM recording_blocks WHERE material_id = ?", (material_id,))
    conn.execute("DELETE FROM recording_materials WHERE id = ?", (material_id,))


async def sync_recording_index(
    index_path: Path,
    recordings_dir: Path,
    embedder: Embedder,
) -> dict[str, int]:
    """Bring recording passages in index.sqlite in line with the recordings on disk.

    Only passages whose embedded text is new are sent to the embedding model.
    Recordings whose transcript has not changed are skipped entirely.
    """
    summary = {
        "recordings": 0,
        "updated": 0,
        "removed": 0,
        "embedded_chunks": 0,
        "reused_chunks": 0,
    }
    conn = sqlite3.connect(index_path)
    try:
        ensure_recording_tables(conn)
        existing = {
            (r[0], r[1]): (r[2], r[3])
            for r in conn.execute(
                "SELECT course_slug, lecture_slug, id, source_hash FROM recording_materials"
            )
        }
        seen: set[tuple[str, str]] = set()
        for course, lecture, rec_file in discover_recordings(recordings_dir):
            if not _lecture_in_catalog(conn, course, lecture):
                continue
            try:
                lines, source_locale = load_recording_lines(rec_file)
            except (OSError, ValueError) as e:
                logger.warning(
                    "recording transcript unreadable: %s (%s)", rec_file, type(e).__name__
                )
                continue
            if not lines:
                continue
            seen.add((course, lecture))
            summary["recordings"] += 1
            label = lecture_label(lecture, _lecture_title(conn, course, lecture))
            passages = group_passages(lines)
            contents = [passage_content(p, source_locale, label) for p in passages]
            source_hash = _hash(json.dumps([label, contents], ensure_ascii=False))
            previous = existing.get((course, lecture))
            if previous is not None and previous[1] == source_hash:
                continue

            material_id = str(recording_material_id(course, lecture))
            # Keep embeddings of chunk texts that are unchanged, from any recording.
            cached: dict[str, bytes] = {}
            for text_hash, blob in conn.execute(
                "SELECT text_hash, embedding FROM recording_chunks"
            ):
                cached.setdefault(text_hash, blob)
            if previous is not None:
                _delete_recording(conn, previous[0])

            conn.execute(
                "INSERT INTO recording_materials (id, course_slug, lecture_slug, title, label, source_hash)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (material_id, course, lecture, label, label, source_hash),
            )
            pending: list[tuple[str, int, str, str]] = []
            for passage, content in zip(passages, contents, strict=True):
                block_id = str(recording_block_id(course, lecture, passage.number))
                conn.execute(
                    "INSERT INTO recording_blocks (id, material_id, block_number, content, start, end)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (block_id, material_id, passage.number, content, passage.start, passage.end),
                )
                for line in passage.lines:
                    conn.execute(
                        "INSERT INTO recording_lines (block_id, line_idx, start, end, texts)"
                        " VALUES (?, ?, ?, ?, ?)",
                        (
                            block_id,
                            line.idx,
                            line.start,
                            line.end,
                            json.dumps(line.texts, ensure_ascii=False),
                        ),
                    )
                chunks = chunk_text(content) or []
                if not chunks:
                    pending.append((block_id, 1, content, _hash(content)))
                for chunk in chunks:
                    pending.append(
                        (block_id, chunk.chunk_idx, chunk.chunk_text, _hash(chunk.chunk_text))
                    )

            missing = list(dict.fromkeys(h for _, _, _, h in pending if h not in cached))
            by_hash = {h: t for _, _, t, h in pending}
            for i in range(0, len(missing), _EMBED_BATCH_SIZE):
                batch = missing[i : i + _EMBED_BATCH_SIZE]
                vectors = await embedder.embed_batch([by_hash[h] for h in batch])
                for h, vector in zip(batch, vectors, strict=True):
                    cached[h] = _blob(vector)
                summary["embedded_chunks"] += len(batch)
            for block_id, chunk_idx, text, text_hash in pending:
                if text_hash not in missing:
                    summary["reused_chunks"] += 1
                conn.execute(
                    "INSERT INTO recording_chunks (block_id, chunk_idx, chunk_text, text_hash, embedding)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (block_id, chunk_idx, text, text_hash, cached[text_hash]),
                )
            summary["updated"] += 1

        for key, (material_id, _) in existing.items():
            if key not in seen:
                _delete_recording(conn, material_id)
                summary["removed"] += 1
        conn.commit()
    finally:
        conn.close()
    return summary
