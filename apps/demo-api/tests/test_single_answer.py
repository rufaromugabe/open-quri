"""Only the final answer and its own citations reach the student and the saved thread."""

import json
import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from src.config import AgentSettings
from src.infrastructure.embeddings import GEMINI_EMBEDDING_MODEL
from src.infrastructure.index_builder import build_index
from src.infrastructure.index_db import connect_index
from src.main import create_app
from tests.conftest import FakeEmbedder, parse_sse_events

DRAFT = "The first draft says that a perceptron is the simplest neural network."
FINAL = "This final answer explains that convolutional layers extract local features from images."


def tool(name: str, args: dict[str, Any], index: int = 1) -> dict[int, DeltaToolCall]:
    return {
        index: DeltaToolCall(
            name=name, json_args=json.dumps(args), tool_call_id=f"invented-{name}-{index}"
        )
    }


class Provider:
    def __init__(self, models: dict[str, Model]):
        self.models = models

    def create_chat_model(self, model_name: str) -> Model:
        return self.models[model_name]

    def create_embedder(self) -> FakeEmbedder:
        return FakeEmbedder(GEMINI_EMBEDDING_MODEL)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario",
    ["main", "backup-empty", "backup-429", "changed-sources", "language-correction"],
)
async def test_double_answer_sends_and_saves_only_final_answer(
    materials_dir: Path, tmp_path: Path, scenario: str
) -> None:
    index = tmp_path / "index.sqlite"
    await build_index(materials_dir, index, FakeEmbedder(GEMINI_EMBEDDING_MODEL))
    conn: sqlite3.Connection = connect_index(index)

    first_basis = tool(
        "record_answer_basis", {"answer_type": "grounded", "used_source_refs": ["S1"]}
    )
    search = [tool("keyword_search", {"query": "パーセプトロン"})]
    second_search = [
        {
            2: DeltaToolCall(
                name="vector_search",
                json_args=json.dumps({"query": "畳み込み"}),
                tool_call_id="invented-second-search",
            )
        }
    ]
    # Each step is (model that receives the request, chunks or failure).
    steps: list[tuple[str, Any]] = [
        ("main", search),
        ("main", second_search),
        ("main", [DRAFT, first_basis]),
    ]
    final = FINAL
    expected_ref = "S1"
    responder = "main"
    if scenario in ("backup-empty", "changed-sources"):
        steps.append(("main", [" "]))
        responder = "backup"
    elif scenario == "backup-429":
        steps.append(("main", 429))
        responder = "backup"
    if scenario == "changed-sources":
        steps.append(
            (
                "backup",
                [
                    {
                        3: DeltaToolCall(
                            name="record_answer_basis",
                            json_args=json.dumps(
                                {"answer_type": "grounded", "used_source_refs": ["S2"]}
                            ),
                            tool_call_id="invented-replacement-basis",
                        )
                    }
                ],
            )
        )
        expected_ref = "S2"
        responder = "main"
    if scenario == "language-correction":
        steps.append(("main", ["畳み込み層は画像から局所的な特徴を抽出するために使われます。"]))
        responder = "backup"
    steps.append((responder, [final]))

    def make(name: str) -> FunctionModel:
        async def stream(
            _messages: list[ModelMessage],
            _info: AgentInfo,
        ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
            assert steps, f"unexpected call to {name}"
            expected, output = steps.pop(0)
            assert name == expected
            if output == 429:
                raise ModelHTTPError(status_code=429, model_name=name, body="busy")
            for chunk in output:
                yield chunk

        return FunctionModel(stream_function=stream, model_name=name)

    settings = AgentSettings(
        llm_provider="gemini",
        openai_api_key="",
        gemini_api_key="gemini-fake-key",
        answer_agent_model_name="main",
        chat_backup_model_name="backup",
        chat_db_path=str(tmp_path / "chat.sqlite"),
        materials_dir=str(materials_dir),
        quri_trace=True,
        quri_trace_file=str(tmp_path / "traces.jsonl"),
    )
    app = create_app(
        settings,
        index_conn=conn,
        llm_provider=Provider({"main": make("main"), "backup": make("backup")}),
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as c:
            response = await c.post(
                "/v1/chat",
                json={
                    "message": "What does the lecturer say about neural networks?",
                    "request_token": "550e8400-e29b-41d4-a716-446655440001",
                },
            )
            assert response.status_code == 200
            events = parse_sse_events(response.text)
            assert not steps
            text = "".join(e["delta"] for e in events if e.get("type") == "text-delta")
            assert text == final
            assert events[-1] == {"type": "finish", "reason": "stop"}
            citations = [e for e in events if e.get("type") == "source-document"]
            assert len(citations) == 1

            trace = json.loads((tmp_path / "traces.jsonl").read_text(encoding="utf-8"))
            assert trace["answer"] == final
            results = [r for call in trace["tool_calls"] for r in call["results"]]
            unique: dict[str, dict[str, Any]] = {}
            for result in results:
                unique.setdefault(result["block_id"], result)
            expected_block = list(unique.values())[int(expected_ref[1:]) - 1]
            assert trace["answer_basis"]["accepted_ids"] == [expected_block["block_id"]]
            assert citations[0]["excerpt"] in expected_block["excerpt"] or (
                expected_block["excerpt"] in citations[0]["excerpt"]
            )

            thread_id = next(
                e["data"]["threadId"] for e in events if e.get("type") == "data-thread"
            )
            saved = await c.get(f"/v1/threads/{thread_id}")
            assert saved.status_code == 200
            assistant = [m for m in saved.json()["messages"] if m["role"] != "user"]
            assert len(assistant) == 1
            assert assistant[0]["content"] == final
            assert [x["title"] for x in assistant[0]["citations"]] == [
                x["title"] for x in citations
            ]
    finally:
        conn.close()
