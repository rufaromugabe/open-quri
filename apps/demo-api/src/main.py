"""Composition Root - アプリケーションエントリーポイント"""

import asyncio
import logging
import mimetypes
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from quri_chat_core.application.chat_engine import ChatEngine
from quri_chat_core.infrastructure.agent_factory import DEFAULT_USAGE_LIMITS
from quri_chat_core.retriever import build_retrieval_tool_factory
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.application.chat import ChatUseCase
from src.config import AgentSettings, LlmProviderName
from src.infrastructure.catalog_query_service import CatalogQueryService
from src.infrastructure.chat_db import init_chat_db
from src.infrastructure.index_db import connect_index, ensure_index_embedding_model
from src.infrastructure.lecture_allowlist import (
    LectureAllowlistMiddleware,
    apply_lecture_allowlist,
)
from src.infrastructure.llm_provider import LlmProvider, create_llm_provider
from src.infrastructure.recording_citations import RecordingCitationEngine
from src.infrastructure.recording_index import (
    ensure_recording_tables,
    recording_tables_exist,
    sync_recording_index,
)
from src.infrastructure.repositories.thread_repository import SqliteThreadRepository
from src.infrastructure.retrieval.sqlite_retriever import (
    SqliteKeywordRetriever,
    SqliteVectorRetriever,
)
from src.infrastructure.trace_log import IndexVersion, TraceLog
from src.presentation.rest.courses import router as courses_router
from src.presentation.rest.health import router as health_router
from src.presentation.rest.messages import router as messages_router
from src.presentation.rest.quiz import router as quiz_router
from src.presentation.rest.recordings import router as recordings_router
from src.presentation.rest.threads import router as threads_router
from src.presentation.rest.users import router as users_router
from src.presentation.streaming.chat import router as chat_router

logger = logging.getLogger(__name__)

mimetypes.add_type("video/mp4", ".m4s")
mimetypes.add_type("application/vnd.apple.mpegurl", ".m3u8")

_EXAMPLE_MODEL_NAMES: dict[LlmProviderName, str] = {
    "openai": "gpt-5.6-luna",
    "gemini": "gemini-3.5-flash-lite（Gemini API の無料枠で使える）",
}


def _run_sync(coro):  # type: ignore[no-untyped-def]
    """Run a coroutine from the app factory, even when a loop is already running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class QuestionLimiter:
    """Site-wide cap on chat questions in a rolling hour, so paid model use stays bounded."""

    def __init__(self, per_hour: int):
        from collections import deque

        self.per_hour = per_hour
        self._times: deque[float] = deque()

    def allow(self) -> bool:
        import time

        if self.per_hour <= 0:
            return True
        now = time.monotonic()
        while self._times and now - self._times[0] >= 3600:
            self._times.popleft()
        if len(self._times) >= self.per_hour:
            return False
        self._times.append(now)
        return True


def validate_settings(settings: AgentSettings) -> None:
    """起動時設定検証

    Raises:
        RuntimeError: 必須設定が未設定の場合
    """
    settings.require_api_key()
    if not settings.answer_agent_model_name:
        raise RuntimeError(
            "ANSWER_AGENT_MODEL_NAME が設定されていません。\n"
            ".env ファイルに以下を設定してください:\n"
            "  ANSWER_AGENT_MODEL_NAME=<model-name>  # 例: "
            f"{_EXAMPLE_MODEL_NAMES[settings.llm_provider]}"
        )


def build_trace_log(settings: AgentSettings) -> TraceLog | None:
    """QURI_TRACE=1 のときだけ、回答までの流れを書き出す TraceLog を作る"""
    if not settings.quri_trace:
        return None
    return TraceLog(
        trace_file=Path(settings.quri_trace_file),
        # 起動時に開いた索引を、回答に使った索引の版として記録する
        index=IndexVersion.of(Path(settings.index_db_path)),
        out=sys.stdout,
    )


def create_app(
    settings: AgentSettings | None = None,
    *,
    chat_engine: ChatEngine | None = None,
    index_conn: sqlite3.Connection | None = None,
    llm_provider: LlmProvider | None = None,
) -> FastAPI:
    """FastAPI アプリを生成する。

    Args:
        settings: 設定。None の場合は AgentSettings() で環境変数・.env から読み込む。
        chat_engine: テスト用フェイクエンジン。None の場合は PydanticAIChatEngine を生成。
        index_conn: テスト用索引コネクション。None の場合は settings.index_db_path から接続。
        llm_provider: テスト用 LlmProvider（HTTP を差し替えたもの）。None の場合は
            settings.llm_provider から生成。chat_engine を注入したときは使わない。

    Raises:
        RuntimeError: LLM_PROVIDER に対応する API キー / ANSWER_AGENT_MODEL_NAME が未設定
        IndexNotFoundError: index.sqlite が見つからない
        IndexEmbeddingModelMismatchError: 索引の埋め込みモデルが LLM_PROVIDER の埋め込みと違う
    """
    if settings is None:
        settings = AgentSettings()

    validate_settings(settings)

    # 索引 DB 接続
    _index_conn: sqlite3.Connection
    startup_provider: LlmProvider | None = llm_provider
    if index_conn is not None:
        _index_conn = index_conn
    else:
        index_path = Path(settings.index_db_path)
        if index_path.exists():
            # Make sure the recording tables exist before the read-only connection opens.
            writable = sqlite3.connect(index_path)
            try:
                had_tables = recording_tables_exist(writable)
                if not had_tables:
                    # Back up the index on the data volume before recordings are first added.
                    backup = index_path.with_name(index_path.name + ".before-recordings.bak")
                    if not backup.exists():
                        dest = sqlite3.connect(backup)
                        try:
                            writable.backup(dest)
                        finally:
                            dest.close()
                ensure_recording_tables(writable)
                writable.commit()
            finally:
                writable.close()
            if settings.recording_index_on_startup and chat_engine is None:
                try:
                    # Indexing runs on a temporary event loop. A Vertex client used there
                    # keeps connections tied to that loop, and the next chat request then
                    # fails with "Event loop is closed". Use a separate client for indexing.
                    sync_provider = (
                        llm_provider if llm_provider is not None else create_llm_provider(settings)
                    )
                    summary = _run_sync(
                        sync_recording_index(
                            index_path,
                            Path(settings.recordings_dir),
                            sync_provider.create_embedder(),
                        )
                    )
                    logger.info("recording index sync: %s", summary)
                except Exception as e:  # keep serving even if recordings cannot be indexed
                    logger.warning("recording index sync skipped: %s", type(e).__name__)
        _index_conn = connect_index(index_path)  # IndexNotFoundError を伝播

    lecture_limit = apply_lecture_allowlist(_index_conn, settings.lecture_allowlist)

    # チャット DB 初期化
    chat_conn = init_chat_db(Path(settings.chat_db_path))

    # インフラ層の構築
    catalog_service = CatalogQueryService(_index_conn, public_base_url=settings.public_base_url)
    thread_repo = SqliteThreadRepository(chat_conn)
    trace_log = build_trace_log(settings)

    # エンジン構築（テスト時は注入されたエンジンを使用）
    if chat_engine is None:
        if llm_provider is None:
            llm_provider = startup_provider or create_llm_provider(settings)
        model = llm_provider.create_chat_model(settings.answer_agent_model_name)
        backup_name = settings.chat_backup_model_name.strip()
        if (
            backup_name
            and backup_name != settings.answer_agent_model_name
            and settings.llm_provider in ("vertex", "gemini")
        ):
            from src.infrastructure.model_fallback import BackupModel

            model = BackupModel(model, llm_provider.create_chat_model(backup_name))
        embedder = llm_provider.create_embedder()
        # IndexEmbeddingModelMismatchError を伝播（違うモデルの埋め込みでは検索が的外れになる）
        ensure_index_embedding_model(_index_conn, embedder.model)
        # ツール名・説明は matsuolab/quri の検索ツール（keyword_search_tool / material_search_tool）と同一にする
        keyword_factory = build_retrieval_tool_factory(
            SqliteKeywordRetriever(_index_conn),
            tool_name="keyword_search",
            description=(
                "Search course materials by keyword using ILIKE matching.\n\n"
                "Args:\n"
                "    query: Space-separated keywords. Wrap multi-word phrases in double quotes "
                'to keep them together, e.g. `"Fast R-CNN" perceptron "machine learning"`. '
                "Each token is matched independently with OR logic.\n"
            ),
        )
        vector_factory = build_retrieval_tool_factory(
            SqliteVectorRetriever(_index_conn, embedder),
            tool_name="vector_search",
            description=(
                "Search course materials by semantic similarity.\n\nArgs:\n    query: Search query\n"
            ),
        )
        from quri_chat_core.infrastructure.pydantic_ai_engine import PydanticAIChatEngine

        from src.infrastructure.chat_policy import ChatPolicyModel
        from src.infrastructure.model_fallback import BackupModel

        chat_limits = replace(DEFAULT_USAGE_LIMITS, tool_calls_limit=8)
        model = ChatPolicyModel(
            model,
            chat_limits,
            backup=model.backup if isinstance(model, BackupModel) else None,
        )
        chat_engine = PydanticAIChatEngine(
            model=model,
            final_answer_only=True,
            tool_factories=[keyword_factory, vector_factory],
            usage_limits=chat_limits,
            trace_sink=trace_log.receive if trace_log is not None else None,
            extra_instructions=(
                "Some search results are passages from a lecture recording transcript. "
                "Each line in them starts with its time in the recording, like [28:12]. "
                "When a recording passage supports the answer, include its source reference "
                "in used_source_refs, just like a material. The app turns it into a link "
                "to that moment in the recording. Do not write timestamps in the answer text. "
                "If the searches do not find the topic, say that the lecture does not cover it "
                "and stop searching. Do not keep searching for the same missing topic."
            ),
        )
        chat_engine = RecordingCitationEngine(
            chat_engine, _index_conn, public_base_url=settings.public_base_url
        )
        from src.infrastructure.reliable_chat import ReliableChatEngine

        chat_engine = ReliableChatEngine(chat_engine)

    # アプリケーション層の構築
    use_case = ChatUseCase(thread_repo, chat_engine, catalog_service, trace_recorder=trace_log)

    # FastAPI アプリ生成
    app = FastAPI(title="Quri Agent API", version="0.1.0")

    @app.exception_handler(RequestValidationError)
    async def request_validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        detail = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": detail},
        )

    # DNS rebinding 対策: Host をループバックと PUBLIC_BASE_URL のホストに限る
    allowed_hosts = {"localhost", "127.0.0.1", "[::1]"}
    public_host = urlsplit(settings.public_base_url).hostname
    if public_host:
        allowed_hosts.add(public_host)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=sorted(allowed_hosts))

    if lecture_limit is not None:
        app.add_middleware(LectureAllowlistMiddleware, limit=lecture_limit)

    # CORS 設定
    cors_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 静的ファイルのマウント（教材ファイル配信）
    materials_path = Path(settings.materials_dir)
    if materials_path.exists():
        app.mount(
            "/static/materials",
            StaticFiles(directory=str(materials_path)),
            name="materials",
        )

    recordings_path = Path(settings.recordings_dir)
    if recordings_path.exists():
        app.mount(
            "/static/recordings",
            StaticFiles(directory=str(recordings_path)),
            name="recordings",
        )

    # アプリ状態への格納
    app.state.lecture_limit = lecture_limit
    app.state.thread_repo = thread_repo
    app.state.catalog_service = catalog_service
    app.state.chat_use_case = use_case
    app.state.settings = settings
    app.state.chat_conn = chat_conn
    app.state.index_conn = _index_conn
    app.state.question_limiter = QuestionLimiter(settings.chat_questions_per_hour)

    # ルーターの登録
    app.include_router(health_router)
    app.include_router(users_router)
    app.include_router(courses_router)
    app.include_router(recordings_router)
    app.include_router(threads_router)
    app.include_router(messages_router)
    app.include_router(quiz_router)
    app.include_router(chat_router)

    return app


# エントリーポイント（uvicorn ファクトリモード）
# 実際の起動は: uv run uvicorn "src.main:create_app" --factory --reload --port 8001
# テスト時は conftest.py で create_app(settings, chat_engine=fake, index_conn=conn) を直接呼ぶ。
