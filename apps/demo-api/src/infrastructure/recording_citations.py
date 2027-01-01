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
from urllib.parse import parse_qs, quote, urlsplit

from quri_chat_core.application.chat_engine_event import (
    ChatEngineEvent,
    TextDelta,
    TokenUsage,
    ToolOutputAvailable,
)
from quri_chat_core.domain.entities.message import Message
from quri_chat_core.domain.value_objects.resolved_scope import ResolvedScope
from quri_chat_core.domain.value_objects.source_document import SourceDocument

from src.infrastructure.recording_index import (
    RECORDING_URI_PREFIX,
    format_time_range,
    recording_tables_exist,
)

RECORDING_MEDIA_TYPE = "video/mp4"
MAX_MOMENT_RANGE_SECONDS = 90.0
ADJACENT_GAP_SECONDS = 15.0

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


def _span_nearest_first_step(answer: str, spans: list[str]) -> str | None:
    """The highlighted claim closest to the words that say it is the first step."""
    marker = _FIRST_STEP_RE.search(answer)
    if marker is None:
        return None
    best = None
    best_dist = None
    for match in _EMPHASIS_RE.finditer(answer):
        span = next(g for g in match.groups() if g)
        if span not in spans:
            continue
        dist = min(abs(match.start() - marker.end()), abs(marker.start() - match.end()))
        if best_dist is None or dist < best_dist:
            best_dist = dist
            best = span
    return best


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
        claim = _span_nearest_first_step(answer, spans)
        if claim is not None:
            best_line = None
            best_score = 0.0
            for line in lines:
                score, _ = _span_match(line, [claim])
                if score > best_score:
                    best_score = score
                    best_line = line
            if best_line is not None and best_score >= 0.6:
                return best_line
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
    base = uri[len(RECORDING_URI_PREFIX) :].split("?", 1)[0].split("#", 1)[0]
    parts = base.split("/")
    if len(parts) != 2 or not all(parts):
        return None
    return parts[0], parts[1]


def recording_link(
    base_url: str,
    course: str,
    lecture: str,
    seconds: float,
    end_seconds: float | None = None,
) -> str:
    base = base_url.rstrip("/")
    start = max(0.0, seconds)
    url = (
        f"{base}/courses/{quote(course)}/lectures/{quote(lecture)}/recording"
        f"?t={start:.2f}"
    )
    if end_seconds is not None and end_seconds > start:
        capped_end = min(end_seconds, start + MAX_MOMENT_RANGE_SECONDS)
        url += f"&end={capped_end:.2f}"
    return url


def choose_range(
    lines: list[TranscriptLine],
    anchor: TranscriptLine,
    *,
    answer: str,
    question: str,
    max_seconds: float = MAX_MOMENT_RANGE_SECONDS,
) -> tuple[float, float]:
    """Build a (start, end) range from anchor and adjacent supporting lines, capped at ~90 s."""
    start = max(0.0, anchor.start)
    end = max(anchor.end, start)
    try:
        idx = lines.index(anchor)
    except ValueError:
        return start, min(end, start + max_seconds)

    query_feats = _content_features(answer) | _content_features(question)
    for line in lines[idx + 1 :]:
        if line.start - end > ADJACENT_GAP_SECONDS:
            break
        if line.end - start > max_seconds:
            break
        line_feats = _content_features(" ".join(line.texts.values()))
        if line_feats & query_feats:
            end = max(end, line.end)
        else:
            break
    return start, min(end, start + max_seconds)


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
    line = prefer_named_term(lines, line, question)
    line = prefer_following_step(lines, line, question=question, answer=answer)
    if line is None:
        return doc
    # Validate against the stored transcript: the time must be a stored line start.
    stored = conn.execute(
        "SELECT 1 FROM recording_lines WHERE block_id = ? AND line_idx = ? AND start = ?",
        (str(row[0]), line.idx, line.start),
    ).fetchone()
    if stored is None:
        return doc
    start, end = choose_range(lines, line, answer=answer, question=question)
    range_lines = [item for item in lines if item.start >= start - 0.05 and item.end <= end + 0.05]
    if not range_lines:
        range_lines = [line]
    label = str(row[1])
    excerpt = " / ".join(dict.fromkeys(t for item in range_lines for t in item.texts.values()))
    end_arg = end if end > start else None
    return replace(
        doc,
        title=f"{label}, {format_time_range(start, end_arg)}",
        excerpt=excerpt,
        media_type=RECORDING_MEDIA_TYPE,
        document_type="link",
        source_uri=recording_link(public_base_url, course, lecture, start, end_arg),
        page_number=None,
    )


_KANJI_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_KATAKANA_RE = re.compile(r"[\u30a0-\u30ff]")


def _content_features(text: str) -> set[str]:
    """Features that carry topic words, leaving out Japanese grammar fragments.

    Character bigrams such as して or ます appear in almost every Japanese sentence, so a
    passage about something else can look related. Keep Latin words, and bigrams that
    contain kanji or katakana.
    """
    kept: set[str] = set()
    for feature in _features(text):
        if feature.isascii() or _KANJI_RE.search(feature) or _KATAKANA_RE.search(feature):
            kept.add(_prefix(feature))
    return kept


def _question_terms(question: str) -> list[str]:
    """Acronyms and Latin terms named in the question, such as EDA."""
    terms = re.findall(r"\(([A-Za-z][A-Za-z0-9]{1,8})\)", question)
    terms += re.findall(r"\b[A-Z]{2,8}\b", question)
    return list(dict.fromkeys(t.lower() for t in terms))


def _line_has_term(line: TranscriptLine, terms: list[str]) -> bool:
    for term in terms:
        for text in line.texts.values():
            if re.search(rf"\b{re.escape(term)}\b", text.lower()):
                return True
    return False


_AFTER_RE = re.compile(
    r"\bafter\b|\bfollows\b|\bfollowing\b|次に|の後|あと|después|despues|siguiente",
    re.I,
)


def prefer_named_term(
    lines: list[TranscriptLine], chosen: TranscriptLine | None, question: str
) -> TranscriptLine | None:
    """If the question names a term such as EDA, prefer the line that states that term."""
    if chosen is None:
        return chosen
    terms = _question_terms(question)
    if not terms or _line_has_term(chosen, terms):
        return chosen
    for line in lines:
        if _line_has_term(line, terms):
            return line
    return chosen


def _best_span(line: TranscriptLine, spans: list[str]) -> str | None:
    best = 0.0
    which: str | None = None
    for span in spans:
        score, matched = _span_match(line, [span])
        if score > best:
            best = score
            which = matched if score >= 0.8 else None
    return which


def prefer_following_step(
    lines: list[TranscriptLine],
    chosen: TranscriptLine | None,
    *,
    question: str,
    answer: str,
) -> TranscriptLine | None:
    """For 'what comes after X', move from the line that states X to the next step."""
    if chosen is None or not _AFTER_RE.search(question):
        return chosen
    spans = emphasized_spans(answer)
    if not spans:
        return chosen
    try:
        index = lines.index(chosen)
    except ValueError:
        return chosen
    if index + 1 >= len(lines):
        return chosen
    nxt = lines[index + 1]
    chosen_span = _best_span(chosen, spans)
    next_span = _best_span(nxt, spans)
    if next_span is None or chosen_span is None or next_span == chosen_span:
        return chosen
    question_feats = _content_features(question)
    chosen_q = len(_content_features(chosen_span) & question_feats)
    next_q = len(_content_features(next_span) & question_feats)
    if chosen_q > next_q:
        return nxt
    return chosen


def line_states_claim(line: TranscriptLine, answer: str) -> bool:
    return _span_match(line, emphasized_spans(answer))[0] >= 0.8


_NOT_COVERED_RE = re.compile(
    r"no mention|not mention|does not contain information|doesn't contain information|no information about|does not cover|doesn't cover|not covered|do not mention|"
    r"no mencion|no se mencion|no hace una menci|no habla|no se discute|ninguna menci|no contiene(?:n)? informaci|no contienen informaci|no hace referencia|no hay informaci|no cubre|no aborda|"
    r"言及していません|言及していない|触れていません|触れていない|説明していません|記載はありません|扱っていません|含まれていません",
    re.I,
)


def answer_says_not_covered(answer: str) -> bool:
    return bool(_NOT_COVERED_RE.search(answer))


_RECORDING_HEADER_RE = re.compile(r"\[Lecture recording transcript:[^\]]*\]")
_LINE_TIME_RE = re.compile(r"^\[(\d+):(\d{2})(?::(\d{2}))?\]", re.M)


def recording_starts_in_tool_output(text: str) -> list[float]:
    """Start times of transcript lines inside recording passages of a search result."""
    starts: list[float] = []
    headers = list(_RECORDING_HEADER_RE.finditer(text))
    for i, header in enumerate(headers):
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        chunk = text[header.end() : end]
        # Stop at the next source marker so a following material is not included.
        cut = chunk.find("[quri:source:")
        if cut != -1:
            chunk = chunk[:cut]
        for match in _LINE_TIME_RE.finditer(chunk):
            a, b, c = match.groups()
            if c is None:
                starts.append(int(a) * 60 + int(b))
            else:
                starts.append(int(a) * 3600 + int(b) * 60 + int(c))
    return starts


def _lines_for_citation(conn: sqlite3.Connection, doc: SourceDocument) -> list[TranscriptLine]:
    """Lines of the passage a rewritten recording citation came from."""
    url = doc.source_uri or ""
    if "/recording?t=" not in url:
        return []
    start, _ = _moment_range(doc)
    if start < 0:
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
        (course, lecture, start),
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
        # Hold the answer until its citations are known, so recording moments can be
        # placed inside the text. The demo buffers the whole answer before sending it.
        events: list[ChatEngineEvent] = []
        async for event in self._inner.stream_response(  # type: ignore[attr-defined]
            message, history, resolved_scope
        ):
            events.append(event)

        text = "".join(e.content for e in events if isinstance(e, TextDelta))
        tool_texts: list[str] = []
        docs: list[SourceDocument] = []
        for event in events:
            if isinstance(event, ToolOutputAvailable):
                result = event.output.get("result")
                if isinstance(result, str):
                    tool_texts.append(result)
            elif isinstance(event, SourceDocument):
                docs.append(event)
        citations = self._finish(docs, text, message)
        not_covered = answer_says_not_covered(text)
        if not_covered:
            citations = [doc for doc in citations if not is_recording_moment(doc)]
        has_recording = any(is_recording_moment(doc) for doc in citations)
        if not has_recording and not citations:
            citations = self._recover(tool_texts, text, message, resolved_scope)
            if not_covered:
                citations = [doc for doc in citations if not is_recording_moment(doc)]

        chipped, placed = place_moment_chips(text, citations, message)
        kept = [
            doc
            for i, doc in enumerate(citations)
            if not (i in placed and is_recording_moment(doc))
        ]

        text_sent = False
        for event in events:
            if isinstance(event, TextDelta):
                if not text_sent:
                    text_sent = True
                    if chipped:
                        yield TextDelta(content=chipped)
                continue
            if isinstance(event, SourceDocument):
                continue
            if not text_sent and chipped and isinstance(event, TokenUsage):
                text_sent = True
                yield TextDelta(content=chipped)
            yield event
        if not text_sent and chipped:
            yield TextDelta(content=chipped)
        for doc in kept:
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
        if supported and len(supported) != len(recording):
            drop = {id(doc) for doc in recording if doc not in supported}
            rewritten = [doc for doc in rewritten if id(doc) not in drop]
            recording = [doc for doc in recording if doc in supported]
        rewritten = self._drop_lines_off_the_claim(rewritten, recording, answer)
        return merge_adjacent_moments(rewritten)

    def _drop_lines_off_the_claim(
        self,
        rewritten: list[SourceDocument],
        recording: list[SourceDocument],
        answer: str,
    ) -> list[SourceDocument]:
        """Drop a recording link whose line misses the highlighted claim, if another hits it."""
        if len(recording) < 2 or not emphasized_spans(answer):
            return rewritten
        stating = [doc for doc in recording if self._line_states_claim(doc, answer)]
        if not stating or len(stating) == len(recording):
            return rewritten
        drop = {id(doc) for doc in recording if doc not in stating}
        return [doc for doc in rewritten if id(doc) not in drop]

    def _line_states_claim(self, doc: SourceDocument, answer: str) -> bool:
        line = self._cited_line(doc)
        if line is None:
            return True
        return line_states_claim(line, answer)

    def _cited_line(self, doc: SourceDocument) -> TranscriptLine | None:
        start, _ = _moment_range(doc)
        if start < 0:
            return None
        try:
            lines = _lines_for_citation(self._conn, doc)
        except sqlite3.DatabaseError:
            return None
        for line in lines:
            if abs(line.start - start) < 0.05:
                return line
        return None

    def _recover(
        self,
        tool_texts: list[str],
        answer: str,
        question: str,
        scope: ResolvedScope | None,
    ) -> list[SourceDocument]:
        """When the model declared no sources, cite retrieved recording passages that fit."""
        if not tool_texts or not answer.strip() or answer_says_not_covered(answer):
            return []
        if scope is None or not scope.lecture_slug:
            return []
        try:
            if not recording_tables_exist(self._conn):
                return []
        except sqlite3.DatabaseError:
            return []
        starts: list[float] = []
        for text in tool_texts:
            starts.extend(recording_starts_in_tool_output(text))
        if not starts:
            return []
        blocks: dict[str, tuple[str, str, str]] = {}
        for start in starts:
            row = self._conn.execute(
                "SELECT b.id, b.material_id, b.content, m.label FROM recording_lines l "
                "JOIN recording_blocks b ON b.id = l.block_id "
                "JOIN recording_materials m ON m.id = b.material_id "
                "WHERE m.course_slug = ? AND m.lecture_slug = ? AND abs(l.start - ?) < 0.6 LIMIT 1",
                (scope.course_slug, scope.lecture_slug, start),
            ).fetchone()
            if row is not None:
                blocks[str(row[0])] = (str(row[1]), str(row[2]), str(row[3]))
        question_feats = _content_features(question)
        scored: list[tuple[int, SourceDocument]] = []
        from uuid import UUID

        for block_id, (material_id, content, label) in blocks.items():
            lines = passage_lines(self._conn, block_id)
            passage_feats: set[str] = set()
            for line in lines:
                passage_feats |= _content_features(" ".join(line.texts.values()))
            overlap = len(passage_feats & question_feats)
            if overlap < 2:
                continue
            try:
                mid = UUID(material_id)
            except ValueError:
                continue
            doc = SourceDocument(
                source_type="material",
                media_type="text/plain",
                title=label,
                excerpt=content,
                material_id=mid,
                source_uri=f"{RECORDING_URI_PREFIX}{scope.course_slug}/{scope.lecture_slug}",
            )
            rewritten = self._rewrite(doc, answer, question)
            if rewritten.media_type != RECORDING_MEDIA_TYPE:
                continue
            scored.append((overlap, rewritten))
        scored.sort(key=lambda item: item[0], reverse=True)
        chosen = [doc for _, doc in scored[:3]]
        return self._finish(chosen, answer, question) if chosen else []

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



MOMENT_FRAGMENT = "#quri-moment"

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s")
_FENCE_RE = re.compile(r"^\s*(?:\x60\x60\x60|~~~)")
_SENTENCE_END_RE = re.compile(
    r"[。！？!?]+[\"'”’)\]）』」]*|(?<!\d)\.(?:[\"'”’)\]）』」]*)(?=\s|$)|\.(?=[\"'”’)\]）』」]*$)"
)
_TRAILING_MARKUP_RE = re.compile(r"(?:\*\*|__|\*|_|~~|\x60)+$")
_TIME_IN_URL_RE = re.compile(r"/recording\?t=(\d+(?:\.\d+)?)(?:&end=(\d+(?:\.\d+)?))?$")


@dataclass(frozen=True)
class AnswerUnit:
    """A sentence or bullet in the answer, with the offset where a chip goes."""

    start: int
    end: int
    insert_at: int
    text: str


def _unit(answer: str, start: int, end: int) -> AnswerUnit | None:
    raw = answer[start:end]
    stripped = raw.rstrip()
    if not stripped.strip():
        return None
    end = start + len(stripped)
    insert_at = end
    trimmed = _TRAILING_MARKUP_RE.sub("", stripped)
    if trimmed != stripped and trimmed.strip():
        insert_at = start + len(trimmed)
    text = answer[start:insert_at]
    if len(_norm(text)) < 4:
        return None
    return AnswerUnit(start, end, insert_at, text)


def split_answer_units(answer: str) -> list[AnswerUnit]:
    """Split an answer into sentences (and single-sentence bullets) for chip placement."""
    units: list[AnswerUnit] = []
    offset = 0
    in_fence = False
    for line in answer.splitlines(keepends=True):
        line_start = offset
        offset += len(line)
        content = line.rstrip("\r\n")
        if _FENCE_RE.match(content):
            in_fence = not in_fence
            continue
        if in_fence or not content.strip() or _HEADING_RE.match(content):
            continue
        pos = 0
        pieces: list[tuple[int, int]] = []
        for match in _SENTENCE_END_RE.finditer(content):
            pieces.append((pos, match.end()))
            pos = match.end()
        if pos < len(content):
            pieces.append((pos, len(content)))
        for piece_start, piece_end in pieces:
            unit = _unit(answer, line_start + piece_start, line_start + piece_end)
            if unit is not None:
                units.append(unit)
    return units


def is_recording_moment(doc: SourceDocument) -> bool:
    return (
        doc.media_type == RECORDING_MEDIA_TYPE
        and doc.document_type == "link"
        and _TIME_IN_URL_RE.search(doc.source_uri or "") is not None
    )


def _moment_range(doc: SourceDocument) -> tuple[float, float | None]:
    url = doc.source_uri or ""
    match = _TIME_IN_URL_RE.search(url)
    if match is None:
        return -1.0, None
    start = float(match.group(1))
    raw_end = match.group(2)
    if raw_end is None:
        qs = parse_qs(urlsplit(url).query)
        raw_end = qs.get("end", [None])[0]
    if raw_end is not None:
        try:
            end = float(raw_end)
            if end > start:
                return start, min(end, start + MAX_MOMENT_RANGE_SECONDS)
        except ValueError:
            pass
    return start, None


def _moment_seconds(doc: SourceDocument) -> float:
    return _moment_range(doc)[0]


def _moment_marker(doc: SourceDocument) -> str:
    parsed = urlsplit(doc.source_uri)
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    start, end = _moment_range(doc)
    label = format_time_range(start, end)
    return f" [{label}]({path}{MOMENT_FRAGMENT})"


def _replace_title_time(title: str, start: float, end: float | None) -> str:
    stamp = format_time_range(start, end)
    head, sep, _ = title.rpartition(", ")
    if sep:
        return f"{head}, {stamp}"
    return f"{title}, {stamp}"


def _with_range(doc: SourceDocument, start: float, end: float | None) -> SourceDocument:
    parsed = urlsplit(doc.source_uri or "")
    base = f"{parsed.scheme}://{parsed.netloc}{parsed.path}" if parsed.scheme else parsed.path
    query = f"t={start:.2f}"
    if end is not None and end > start:
        capped = min(end, start + MAX_MOMENT_RANGE_SECONDS)
        query += f"&end={capped:.2f}"
    else:
        capped = None
    return replace(
        doc,
        title=_replace_title_time(doc.title, start, capped),
        source_uri=f"{base}?{query}",
    )


def merge_adjacent_moments(
    citations: list[SourceDocument],
    *,
    max_seconds: float = MAX_MOMENT_RANGE_SECONDS,
    max_gap_seconds: float = ADJACENT_GAP_SECONDS,
) -> list[SourceDocument]:
    """Merge adjacent or overlapping recording citations for the same lecture, capped at ~90 s."""
    by_path: dict[str, list[tuple[int, SourceDocument, float, float]]] = {}
    for idx, doc in enumerate(citations):
        if not is_recording_moment(doc):
            continue
        start, end = _moment_range(doc)
        if start < 0:
            continue
        path = urlsplit(doc.source_uri).path
        by_path.setdefault(path, []).append((idx, doc, start, end if end is not None else start))

    if not by_path:
        return citations

    replacements: dict[int, SourceDocument] = {}
    dropped: set[int] = set()
    for items in by_path.values():
        items.sort(key=lambda item: (item[2], item[0]))
        cur_idx, cur_doc, cur_start, cur_end = items[0]
        cur_excerpts = [cur_doc.excerpt] if cur_doc.excerpt else []
        merged_any = False

        def _flush() -> None:
            if not merged_any:
                return
            end_val = min(cur_end, cur_start + max_seconds)
            merged_doc = _with_range(cur_doc, cur_start, end_val if end_val > cur_start else None)
            combined_excerpt = " / ".join(dict.fromkeys(e for e in cur_excerpts if e))
            replacements[cur_idx] = replace(merged_doc, excerpt=combined_excerpt)

        for idx, doc, start, end in items[1:]:
            candidate_end = max(cur_end, end)
            if start <= cur_end + max_gap_seconds and candidate_end - cur_start <= max_seconds:
                cur_end = candidate_end
                if doc.excerpt:
                    cur_excerpts.append(doc.excerpt)
                dropped.add(idx)
                merged_any = True
            else:
                _flush()
                cur_idx, cur_doc, cur_start, cur_end = idx, doc, start, end
                cur_excerpts = [doc.excerpt] if doc.excerpt else []
                merged_any = False
        _flush()

    return [
        replacements.get(i, doc) for i, doc in enumerate(citations) if i not in dropped
    ]


def _placement_features(text: str) -> set[str]:
    """Topic features for placing chips, with file names written the way speech does."""
    text = re.sub(r"\b([a-z]+)\s+dot\s+([a-z]{1,5})\b", r"\1.\2", text, flags=re.I)
    feats = _content_features(text)
    for name in re.findall(r"[a-z0-9_]+\.[a-z]{1,5}\b", text.lower()):
        feats.add(name)
        feats.add(name.replace(".", ""))
    return feats

def _unit_score(unit: AnswerUnit, doc: SourceDocument, question: str) -> float:
    line_feats = _placement_features(doc.excerpt)
    unit_feats = _placement_features(unit.text)
    if not line_feats or not unit_feats:
        return 0.0
    shared = line_feats & unit_feats
    if len(shared) < 2:
        return 0.0
    score = len(shared) / math.sqrt(len(line_feats))
    # Words the question itself uses say less about which sentence a line supports.
    question_feats = _content_features(question)
    score += 0.5 * len(shared - question_feats) / math.sqrt(len(line_feats))
    spans = [span.rsplit('/', 1)[-1] for span in emphasized_spans(unit.text)]
    for span in spans:
        match, _ = _span_match(
            TranscriptLine(0, 0.0, 0.0, {"excerpt": doc.excerpt}),
            [span],
        )
        if match >= 0.6:
            score += 0.6
            break
    return score


def place_moment_chips(
    answer: str, citations: list[SourceDocument], question: str
) -> tuple[str, set[int]]:
    """Insert a time chip after the sentence each recording citation best supports.

    Returns the answer with chips and the indexes of citations that were placed.
    Times come only from the server-chosen citation links.
    """
    moments = [(i, doc) for i, doc in enumerate(citations) if is_recording_moment(doc)]
    if not moments or not answer.strip() or answer_says_not_covered(answer):
        return answer, set()
    units = split_answer_units(answer)
    if not units:
        return answer, set()

    seen_times: set[tuple[str, float]] = set()
    unique: list[tuple[int, SourceDocument]] = []
    for i, doc in moments:
        key = (urlsplit(doc.source_uri).path, _moment_seconds(doc))
        if key in seen_times:
            continue
        seen_times.add(key)
        unique.append((i, doc))
    candidates: list[tuple[float, int, int]] = []
    for i, doc in unique:
        for u, unit in enumerate(units):
            score = _unit_score(unit, doc, question)
            if score >= 0.45:
                candidates.append((score, i, u))
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))

    placed: dict[int, int] = {}
    used_units: set[int] = set()
    done_citations: set[int] = set()
    for _score, i, u in candidates:
        if i in done_citations or u in used_units:
            continue
        placed[u] = i
        used_units.add(u)
        done_citations.add(i)

    if not placed:
        return answer, set()
    insertions = sorted(
        ((units[u].insert_at, _moment_marker(citations[i])) for u, i in placed.items()),
        key=lambda item: item[0],
        reverse=True,
    )
    result = answer
    for at, marker in insertions:
        result = result[:at] + marker + result[at:]
    return result, set(placed.values())
