"""index.sqlite に対するローカル検索（Retriever 実装）

matsuolab/quri の検索ツールの挙動仕様を sqlite で再現する:

- keyword 検索: `PostgresKeywordSearchTool` の ILIKE 検索を LIKE で再現。
  トークン OR マッチ + ヒット数降順、score は 1.0 固定。
- vector 検索: `S3VectorsMaterialSearchTool` を総当たりコサイン類似度で再現。
  チャンク一致をブロック全文に展開する（Small-to-Big）。
- visible フィルタは検索層では行わない（出典表示の境界はエンジン側。
  matsuolab/quri の infra/CLAUDE.md "Chat RAG: visible Semantics" 参照）。
- scope ヒット 0 件でも scope なしで再検索しない（認可境界を越えた漏洩を防ぐポリシー）。
"""

import asyncio
import logging
import shlex
import sqlite3
from array import array
from typing import Any
from uuid import UUID

from quri_chat_core.domain.retrieval import RetrievedBlock

from src.infrastructure.embeddings import Embedder
from src.infrastructure.recording_index import RECORDING_URI_PREFIX, recording_tables_exist

logger = logging.getLogger(__name__)

_MAX_WORDS = 8


def _tokenize(query: str) -> list[str]:
    """クエリ文字列をトークンに分解する（matsuolab/quri の keyword_search_tool と同一）。

    ダブルクォートで囲まれた部分はフレーズとして保持する。
    不正なクォートの場合は素朴な空白分割にフォールバックする。
    """
    lex = shlex.shlex(query, posix=True)
    lex.quotes = '"'
    lex.escape = ""
    lex.whitespace_split = True
    try:
        raw = list(lex)
    except ValueError:
        raw = query.split()
    return list(dict.fromkeys(t for t in raw if t))[:_MAX_WORDS]


def _escape_like(token: str) -> str:
    """LIKE 検索用に特殊文字をエスケープする（ESCAPE '\\' と組み合わせて使用）"""
    token = token.replace("\\", "\\\\")
    token = token.replace("%", "\\%")
    token = token.replace("_", "\\_")
    return token


def _embedding_to_blob(embedding: list[float]) -> bytes:
    """埋め込みベクトルを float32 リトルエンディアン BLOB に変換する"""
    return array("f", embedding).tobytes()


def _blob_to_embedding(blob: bytes) -> array:
    """BLOB を float32 配列に復元する"""
    a = array("f")
    a.frombytes(blob)
    return a


def _cosine_similarity(query: list[float], target: array) -> float:
    """コサイン類似度。OpenAI 埋め込みは単位ベクトルだが、次元数を減らした Gemini 埋め込みや
    フェイク埋め込みは単位ベクトルではないため、正規化込みで計算する。"""
    dot = 0.0
    q_norm = 0.0
    t_norm = 0.0
    for q, t in zip(query, target, strict=True):
        dot += q * t
        q_norm += q * q
        t_norm += t * t
    if q_norm == 0.0 or t_norm == 0.0:
        return 0.0
    return dot / ((q_norm**0.5) * (t_norm**0.5))


# Older lecture transcripts without times are hidden materials. Once the same lecture's
# recording is indexed with times, leave the untimed copy out so it does not take result slots.
_UNTIMED_TRANSCRIPT_EXCLUSION = """
    NOT (
        m.visible = 0
        AND (m.title LIKE '%書き起こし%' OR m.title LIKE '%文字起こし%'
             OR lower(m.title) LIKE '%transcript%')
        AND EXISTS (
            SELECT 1 FROM recording_materials rm
            WHERE rm.course_slug = m.course_slug AND rm.lecture_slug = m.lecture_slug
        )
    )
"""

_RECORDING_COLUMNS = f"""
    b.id            AS block_id,
    b.content       AS content,
    NULL            AS page_number,
    m.id            AS material_id,
    m.label         AS title,
    1               AS visible,
    '{RECORDING_URI_PREFIX}' || m.course_slug || '/' || m.lecture_slug AS file_name,
    m.course_slug   AS course_slug,
    m.lecture_slug  AS lecture_slug,
    b.start         AS recording_start,
    b.end           AS recording_end
"""

# Recordings of lectures hidden by LECTURE_ALLOWLIST are hidden too: the allowlist turns
# `lectures` into a view that lists only the allowed lectures.
_RECORDING_SCOPE_LECTURES = (
    " AND (m.course_slug, m.lecture_slug) IN (SELECT course_slug, slug FROM lectures)"
)

_BLOCK_COLUMNS = """
    b.id            AS block_id,
    b.content       AS content,
    b.page_number   AS page_number,
    m.id            AS material_id,
    m.title         AS title,
    m.visible       AS visible,
    m.file_name     AS file_name,
    m.course_slug   AS course_slug,
    m.lecture_slug  AS lecture_slug,
    NULL            AS recording_start,
    NULL            AS recording_end
"""


def _row_to_block(
    row: sqlite3.Row, *, retrieval_source: str, score: float, content: str | None = None
) -> RetrievedBlock:
    source_uri = row["file_name"]
    rec_start = row["recording_start"]
    rec_end = row["recording_end"]
    if (
        isinstance(source_uri, str)
        and source_uri.startswith(RECORDING_URI_PREFIX)
        and rec_start is not None
    ):
        start = max(0.0, float(rec_start))
        if rec_end is not None and float(rec_end) > start:
            end = min(float(rec_end), start + 90.0)
            source_uri = f"{source_uri}?t={start:.2f}&end={end:.2f}"
        else:
            source_uri = f"{source_uri}?t={start:.2f}"
    return RetrievedBlock(
        block_id=UUID(row["block_id"]),
        content=content if content is not None else row["content"],
        retrieval_source=retrieval_source,  # type: ignore[arg-type]
        title=row["title"],
        material_id=UUID(row["material_id"]),
        visible=bool(row["visible"]),
        source_uri=source_uri,
        score=score,
        page_number=row["page_number"],
        course_slug=row["course_slug"],
        lecture_slug=row["lecture_slug"],
    )


class SqliteKeywordRetriever:
    """LIKE による教材キーワード検索（matsuolab/quri の PostgresKeywordSearchTool 互換）"""

    def __init__(self, conn: sqlite3.Connection, *, top_k: int = 5):
        self._conn = conn
        self._top_k = top_k

    async def search(
        self,
        query: str,
        course_slug: str | None = None,
        lecture_slug: str | None = None,
    ) -> list[RetrievedBlock]:
        return await asyncio.to_thread(self._search_sync, query, course_slug, lecture_slug)

    def _search_sync(
        self,
        query: str,
        course_slug: str | None,
        lecture_slug: str | None,
    ) -> list[RetrievedBlock]:
        words = _tokenize(query)
        if not words:
            logger.info("キーワード検索完了: query=%r, 件数=%d", query, 0)
            return []

        params: list[Any] = []
        like_clauses: list[str] = []
        for word in words:
            like_clauses.append("b.content LIKE ? ESCAPE '\\'")
            params.append(f"%{_escape_like(word)}%")

        where_like = (
            like_clauses[0] if len(like_clauses) == 1 else "(" + " OR ".join(like_clauses) + ")"
        )
        hit_count_expr = " + ".join(
            f"CASE WHEN {clause} THEN 1 ELSE 0 END" for clause in like_clauses
        )
        # hit_count_expr 内のプレースホルダにも同じ値を渡す
        params = params + params

        sql = f"""
            SELECT {_BLOCK_COLUMNS}, ({hit_count_expr}) AS hit_count
            FROM blocks b
            INNER JOIN materials m ON m.id = b.material_id
            WHERE {where_like}
        """

        if course_slug:
            sql += " AND m.course_slug = ?"
            params.append(course_slug)
        if lecture_slug:
            sql += " AND m.lecture_slug = ?"
            params.append(lecture_slug)

        has_recordings = recording_tables_exist(self._conn)
        if has_recordings:
            sql += " AND " + _UNTIMED_TRANSCRIPT_EXCLUSION
        sql += " ORDER BY hit_count DESC, b.rowid DESC LIMIT ?"
        params.append(self._top_k)

        rows = self._conn.execute(sql, params).fetchall()
        ranked: list[tuple[int, int, RetrievedBlock]] = [
            (int(row["hit_count"]), 1, _row_to_block(row, retrieval_source="keyword", score=1.0))
            for row in rows
        ]
        if has_recordings:
            ranked += self._recording_hits(
                like_clauses, hit_count_expr, words, course_slug, lecture_slug
            )
        ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        results = [block for _, _, block in ranked[: self._top_k]]
        logger.info("キーワード検索完了: query=%r, 件数=%d", query, len(results))
        return results

    def _recording_hits(
        self,
        like_clauses: list[str],
        hit_count_expr: str,
        words: list[str],
        course_slug: str | None,
        lecture_slug: str | None,
    ) -> list[tuple[int, int, RetrievedBlock]]:
        params: list[Any] = [f"%{_escape_like(word)}%" for word in words]
        params = params + params
        where_like = (
            like_clauses[0] if len(like_clauses) == 1 else "(" + " OR ".join(like_clauses) + ")"
        )
        sql = f"""
            SELECT {_RECORDING_COLUMNS}, ({hit_count_expr}) AS hit_count
            FROM recording_blocks b
            INNER JOIN recording_materials m ON m.id = b.material_id
            WHERE {where_like}{_RECORDING_SCOPE_LECTURES}
        """
        if course_slug:
            sql += " AND m.course_slug = ?"
            params.append(course_slug)
        if lecture_slug:
            sql += " AND m.lecture_slug = ?"
            params.append(lecture_slug)
        sql += " ORDER BY hit_count DESC, b.rowid DESC LIMIT ?"
        params.append(self._top_k)
        return [
            # On equal hits, prefer the timed recording passage (2 > 1).
            (int(row["hit_count"]), 2, _row_to_block(row, retrieval_source="keyword", score=1.0))
            for row in self._conn.execute(sql, params).fetchall()
        ]


class SqliteVectorRetriever:
    """総当たりコサイン類似度による教材ベクトル検索

    （matsuolab/quri の S3VectorsMaterialSearchTool 互換、Small-to-Big 込み）
    """

    def __init__(self, conn: sqlite3.Connection, embedder: Embedder, *, top_k: int = 5):
        self._conn = conn
        self._embedder = embedder
        self._top_k = top_k

    async def search(
        self,
        query: str,
        course_slug: str | None = None,
        lecture_slug: str | None = None,
    ) -> list[RetrievedBlock]:
        logger.info(
            "RAG 検索開始: query=%r, course=%s, lecture=%s, top_k=%d",
            query,
            course_slug,
            lecture_slug,
            self._top_k,
        )
        embedding = await self._embedder.embed(query)
        results = await asyncio.to_thread(self._search_sync, embedding, course_slug, lecture_slug)
        logger.info("RAG 検索完了: returned=%d", len(results))
        return results

    def _search_sync(
        self,
        embedding: list[float],
        course_slug: str | None,
        lecture_slug: str | None,
    ) -> list[RetrievedBlock]:
        params: list[Any] = []
        sql = f"""
            SELECT {_BLOCK_COLUMNS}, c.chunk_text AS chunk_text, c.embedding AS embedding
            FROM chunks c
            INNER JOIN blocks b ON b.id = c.block_id
            INNER JOIN materials m ON m.id = b.material_id
            WHERE 1 = 1
        """
        # scope ヒット 0 件で scope-less に再検索すると認可境界を越えた漏洩を起こすため、
        # ここでは fallback せず空結果のままにする。
        if course_slug:
            sql += " AND m.course_slug = ?"
            params.append(course_slug)
        if lecture_slug:
            sql += " AND m.lecture_slug = ?"
            params.append(lecture_slug)
        has_recordings = recording_tables_exist(self._conn)
        if has_recordings:
            sql += " AND " + _UNTIMED_TRANSCRIPT_EXCLUSION

        scored: list[tuple[float, sqlite3.Row]] = []
        for row in self._conn.execute(sql, params):
            score = _cosine_similarity(embedding, _blob_to_embedding(row["embedding"]))
            scored.append((score, row))

        if has_recordings:
            rparams: list[Any] = []
            rsql = f"""
                SELECT {_RECORDING_COLUMNS}, c.embedding AS embedding
                FROM recording_chunks c
                INNER JOIN recording_blocks b ON b.id = c.block_id
                INNER JOIN recording_materials m ON m.id = b.material_id
                WHERE 1 = 1{_RECORDING_SCOPE_LECTURES}
            """
            if course_slug:
                rsql += " AND m.course_slug = ?"
                rparams.append(course_slug)
            if lecture_slug:
                rsql += " AND m.lecture_slug = ?"
                rparams.append(lecture_slug)
            best: dict[str, tuple[float, sqlite3.Row]] = {}
            for row in self._conn.execute(rsql, rparams):
                score = _cosine_similarity(embedding, _blob_to_embedding(row["embedding"]))
                prev = best.get(row["block_id"])
                if prev is None or score > prev[0]:
                    best[row["block_id"]] = (score, row)
            scored.extend(best.values())

        scored.sort(key=lambda pair: pair[0], reverse=True)

        # Small-to-Big: チャンク一致をブロック全文（blocks.content）に展開して返す
        return [
            _row_to_block(row, retrieval_source="vector", score=score)
            for score, row in scored[: self._top_k]
        ]
