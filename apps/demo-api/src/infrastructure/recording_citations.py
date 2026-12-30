"""Turn cited recording passages into citations that point at one transcript line.

The answer model only names which search results it used. Which second to open is
decided here, on the server: the line inside the cited passage that best matches the
answer (and the question) is chosen, and its stored start time is used. A time is
never taken from model output, so a citation can only point at a real transcript line.
"""

from __future__ import annotations

import difflib
import json
import math
import re
import sqlite3
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from urllib.parse import quote

from quri_chat_core.application.chat_engine_event import ChatEngineEvent, TextDelta
from quri_chat_core.domain.entities.message import Message
from quri_chat_core.domain.value_objects.resolved_scope import ResolvedScope
from quri_chat_core.domain.value_objects.source_document import SourceDocument

from src.infrastructure.recording_index import (
    RECORDING_URI_PREFIX,
    format_timestamp,
    recording_tables_exist,
)

RECORDING_MEDIA_TYPE = "video/mp4"

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9'\-]*")
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]+")
_STOP = frozenset(
    "the a an and or of to in on for is are was were be been it this that with as at by from "
    "you your we they he she i not but so if then than there their our can will would about "
    "what which who how when where does do did have has had lecture video says said explain "
    "explained explains mention mentioned talk talks about".split()
)


def _features(text: str) -> set[str]:
    text = text.lower()
    feats = {w for w in _WORD_RE.findall(text) if len(w) > 1 and w not in _STOP}
    for run in _CJK_RE.findall(text):
        if len(run) == 1:
            feats.add(run)
        for i in range(len(run) - 1):
            feats.add(run[i : i + 2])
    return feats


@dataclass(frozen=True)
class TranscriptLine:
    idx: int
    start: float
    end: float
    texts: dict[str, str]


def passage_lines(conn: sqlite3.Connection, block_id: str) -> list[TranscriptLine]:
    rows = conn.execute(
        "SELECT line_idx, start, end, texts FROM recording_lines WHERE block_id = ? "
        "ORDER BY start, line_idx",
        (block_id,),
    ).fetchall()
    return [TranscriptLine(int(r[0]), float(r[1]), float(r[2]), json.loads(r[3])) for r in rows]


def _latin_runs(text: str) -> list[str]:
    return [
        m.group(0) for m in re.finditer(r"[a-z][a-z0-9'\-]*(?: [a-z][a-z0-9'\-]*)+", text.lower())
    ]


def _phrase_bonus(question: str, line: TranscriptLine) -> float:
    """Boost a line that repeats a multi-word phrase from the question, such as a term's name."""
    phrases = [p for p in _latin_runs(question) if len(p) >= 8]
    if not phrases:
        return 0.0
    bonus = 0.0
    texts = [t.lower() for t in line.texts.values()]
    for phrase in phrases:
        if any(phrase in t for t in texts):
            bonus += 12.0
    # Also acronyms in parentheses, e.g. (EDA)
    for acr in re.findall(r"\(([A-Za-z]{2,8})\)", question):
        if any(re.search(rf"{acr.lower()}", t) for t in texts):
            bonus += 8.0
    return bonus


_EMPHASIS_RE = re.compile(r'\*\*(.+?)\*\*|「(.+?)」|"(.+?)"|“(.+?)”|`(.+?)`')
_FIRST_STEP_RE = re.compile(
    r"最初|first step|first thing|primer paso|primera etapa|primeros pasos", re.I
)


def _norm(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", text.lower())


def _lcs_len(a: str, b: str) -> int:
    if not a or not b:
        return 0
    return (
        difflib.SequenceMatcher(None, a, b, autojunk=False)
        .find_longest_match(0, len(a), 0, len(b))
        .size
    )


def emphasized_spans(answer: str) -> list[str]:
    spans: list[str] = []
    for match in _EMPHASIS_RE.finditer(answer):
        span = next(g for g in match.groups() if g)
        if len(_norm(span)) >= 5:
            spans.append(span)
    return spans


def _span_match(line: TranscriptLine, spans: list[str]) -> tuple[float, str | None]:
    best = 0.0
    which: str | None = None
    for span in spans:
        ns = _norm(span)
        for text in line.texts.values():
            nt = _norm(text)
            if len(nt) < 8:
                continue
            size = _lcs_len(ns, nt)
            score = size / min(len(ns), len(nt))
            if size >= 5 and score > best:
                best = score
                which = span
    return best, which


def _prefix(feature: str) -> str:
    if feature.isascii() and len(feature) > 5:
        return feature[:5]
    return feature


def refine_line(
    lines: list[TranscriptLine],
    chosen: TranscriptLine | None,
    *,
    answer: str,
    question: str,
) -> TranscriptLine | None:
    """Prefer the line that states an emphasized claim, when that is safe.

    Used when the answer highlights the claim (bold or quotes) and either the
    question asks for the first step, or the highlighted phrase repeats a term
    from the question that the current line does not state.
    """
    if chosen is None or not lines:
        return chosen
    spans = emphasized_spans(answer)
    if not spans:
        return chosen
    if _span_match(chosen, spans)[0] >= 0.8:
        return chosen
    strong: list[tuple[TranscriptLine, str]] = []
    for line in lines:
        score, span = _span_match(line, spans)
        if score >= 0.8 and span is not None:
            strong.append((line, span))
    if not strong:
        return chosen
    if _FIRST_STEP_RE.search(question):
        return strong[0][0]
    question_feats = {_prefix(f) for f in _features(question)}
    related = [
        line for line, span in strong if {_prefix(f) for f in _features(span)} & question_feats
    ]
    if related:
        return related[0]
    return chosen


def passage_supports(lines: list[TranscriptLine], *, question: str, answer: str) -> bool:
    """False when a passage matches neither the question nor an emphasized claim."""
    passage = set()
    for line in lines:
        passage |= {_prefix(f) for f in _features(" ".join(line.texts.values()))}
    question_feats = {_prefix(f) for f in _features(question)}
    if passage & question_feats:
        return True
    span_feats: set[str] = set()
    for span in emphasized_spans(answer):
        span_feats |= {_prefix(f) for f in _features(span)}
    return bool(passage & span_feats)


def choose_line(
    lines: list[TranscriptLine], *, answer: str, question: str
) -> TranscriptLine | None:
    """The line that best supports the answer; ties go to the earlier line.

    Words that occur in only one or two lines of the passage count most (idf), so a
    distinctive term such as "EDA" outweighs words repeated across the passage.
    The question counts too, since it names what the student is looking for.
    """
    if not lines:
        return None
    answer_feats = _features(answer)
    question_feats = _features(question)
    line_feats = [_features(" ".join(line.texts.values())) for line in lines]
    df: dict[str, int] = {}
    for feats in line_feats:
        for f in feats:
            df[f] = df.get(f, 0) + 1
    n = len(lines)
    best: TranscriptLine | None = None
    best_score = 0.0
    for line, feats in zip(lines, line_feats, strict=True):
        score = 0.0
        for f in feats:
            idf = math.log(1 + n / df[f])
            if any(ch.isdigit() for ch in f):
                idf *= 1.5
            if f in answer_feats:
                score += idf
            if f in question_feats:
                score += 2.0 * idf
        score += _phrase_bonus(question, line)
        if score > best_score + 1e-9:
            best_score = score
            best = line
    if best is None:
        # Nothing matched: use the first line with speech rather than inventing a time.
        return lines[0]
    return best


def _parse_recording_uri(uri: str) -> tuple[str, str] | None:
    if not uri.startswith(RECORDING_URI_PREFIX):
        return None
    parts = uri[len(RECORDING_URI_PREFIX) :].split("/")
    if len(parts) != 2 or not all(parts):
        return None
    return parts[0], parts[1]


def recording_link(base_url: str, course: str, lecture: str, seconds: float) -> str:
    base = base_url.rstrip("/")
    return (
        f"{base}/courses/{quote(course)}/lectures/{quote(lecture)}/recording"
        f"?t={max(0.0, seconds):.2f}"
    )


def rewrite_recording_citation(
    conn: sqlite3.Connection,
    doc: SourceDocument,
    *,
    answer: str,
    question: str,
    public_base_url: str,
) -> SourceDocument:
    target = _parse_recording_uri(doc.source_uri)
    if target is None or not recording_tables_exist(conn):
        return doc
    course, lecture = target
    row = conn.execute(
        "SELECT b.id, m.label FROM recording_blocks b "
        "JOIN recording_materials m ON m.id = b.material_id "
        "WHERE m.course_slug = ? AND m.lecture_slug = ? AND b.material_id = ? AND b.content = ?",
        (course, lecture, str(doc.material_id), doc.excerpt),
    ).fetchone()
    if row is None:
        return doc
    lines = passage_lines(conn, str(row[0]))
    line = choose_line(lines, answer=answer, question=question)
    line = refine_line(lines, line, answer=answer, question=question)
    if line is None:
        return doc
    # Validate against the stored transcript: the time must be a stored line start.
    stored = conn.execute(
        "SELECT 1 FROM recording_lines WHERE block_id = ? AND line_idx = ? AND start = ?",
        (str(row[0]), line.idx, line.start),
    ).fetchone()
    if stored is None:
        return doc
    label = str(row[1])
    excerpt = " / ".join(dict.fromkeys(line.texts.values()))
    return replace(
        doc,
        title=f"{label}, {format_timestamp(line.start)}",
        excerpt=excerpt,
        media_type=RECORDING_MEDIA_TYPE,
        document_type="link",
        source_uri=recording_link(public_base_url, course, lecture, line.start),
        page_number=None,
    )


def _lines_for_citation(conn: sqlite3.Connection, doc: SourceDocument) -> list[TranscriptLine]:
    """Lines of the passage a rewritten recording citation came from."""
    url = doc.source_uri or ""
    if "/recording?t=" not in url:
        return []
    try:
        seconds = float(url.rsplit("t=", 1)[1])
    except ValueError:
        return []
    from urllib.parse import unquote

    match = re.search(r"/courses/([^/]+)/lectures/([^/]+)/recording\?t=", url)
    if match is None:
        return []
    course, lecture = unquote(match.group(1)), unquote(match.group(2))
    row = conn.execute(
        "SELECT l.block_id FROM recording_lines l "
        "JOIN recording_blocks b ON b.id = l.block_id "
        "JOIN recording_materials m ON m.id = b.material_id "
        "WHERE m.course_slug = ? AND m.lecture_slug = ? AND abs(l.start - ?) < 0.02 LIMIT 1",
        (course, lecture, seconds),
    ).fetchone()
    if row is None:
        return []
    return passage_lines(conn, str(row[0]))


class RecordingCitationEngine:
    """Wraps the chat engine and rewrites citations of recording passages."""

    def __init__(
        self,
        inner: object,
        conn: sqlite3.Connection,
        *,
        public_base_url: str,
    ):
        self._inner = inner
        self._conn = conn
        self._public_base_url = public_base_url

    async def stream_response(
        self,
        message: str,
        history: tuple[Message, ...],
        resolved_scope: ResolvedScope | None = None,
    ) -> AsyncIterator[ChatEngineEvent]:
        answer: list[str] = []
        pending: list[SourceDocument] = []
        held: list[SourceDocument] = []
        async for event in self._inner.stream_response(  # type: ignore[attr-defined]
            message, history, resolved_scope
        ):
            if isinstance(event, TextDelta):
                answer.append(event.content)
                yield event
            elif isinstance(event, SourceDocument):
                pending.append(event)
            else:
                held.extend(pending)
                pending = []
                for doc in self._finish(held, "".join(answer), message):
                    yield doc
                held = []
                yield event
        held.extend(pending)
        for doc in self._finish(held, "".join(answer), message):
            yield doc

    def _finish(
        self, docs: list[SourceDocument], answer: str, question: str
    ) -> list[SourceDocument]:
        rewritten = [self._rewrite(doc, answer, question) for doc in docs]
        recording = [
            doc
            for doc in rewritten
            if doc.media_type == RECORDING_MEDIA_TYPE and doc.document_type == "link"
        ]
        if len(recording) < 2:
            return rewritten
        supported = [doc for doc in recording if self._passage_supports(doc, answer, question)]
        if not supported or len(supported) == len(recording):
            return rewritten
        drop = {id(doc) for doc in recording if doc not in supported}
        return [doc for doc in rewritten if id(doc) not in drop]

    def _passage_supports(self, doc: SourceDocument, answer: str, question: str) -> bool:
        try:
            lines = _lines_for_citation(self._conn, doc)
        except sqlite3.DatabaseError:
            return True
        if not lines:
            return True
        return passage_supports(lines, question=question, answer=answer)

    def _rewrite(self, doc: SourceDocument, answer: str, question: str) -> SourceDocument:
        try:
            return rewrite_recording_citation(
                self._conn,
                doc,
                answer=answer,
                question=question,
                public_base_url=self._public_base_url,
            )
        except sqlite3.DatabaseError:
            return doc
