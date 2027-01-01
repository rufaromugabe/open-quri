"""Search-budget completion and answer language, with invented models and text."""

from collections.abc import AsyncIterator

import pytest
from pydantic_ai import RunContext
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.usage import UsageLimits
from quri_chat_core.application.chat_engine_event import TextDelta
from quri_chat_core.infrastructure.agent_run_state import AgentRunState
from quri_chat_core.infrastructure.pydantic_ai_engine import PydanticAIChatEngine

from src.infrastructure.chat_policy import ChatPolicyModel, detect_language
from src.infrastructure.model_fallback import BackupModel


@pytest.mark.asyncio
@pytest.mark.parametrize("parallel", [1, 3])
@pytest.mark.parametrize("stubborn", [False, True])
async def test_exhausted_search_budget_returns_final_answer(parallel: int, stubborn: bool) -> None:
    searches: list[str] = []

    async def keyword_search(ctx: RunContext[AgentRunState], query: str) -> str:  # noqa: ARG001
        searches.append(query)
        return "No matching invented material."

    def factory(_scope: object) -> object:
        return keyword_search

    async def stream(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        names = {tool.name for tool in info.function_tools}
        if stubborn or "keyword_search" in names:
            calls = {}
            for i in range(parallel):
                calls[i] = DeltaToolCall(
                    name="keyword_search",
                    json_args='{"query": "invented topic"}',
                    tool_call_id=f"call_{len(messages)}_{i}",
                )
            yield calls
            return
        yield "This lecture does not cover that topic."

    limits = UsageLimits(request_limit=10, tool_calls_limit=4)
    model = ChatPolicyModel(FunctionModel(stream_function=stream), limits)
    engine = PydanticAIChatEngine(
        model=model,
        tool_factories=[factory],  # type: ignore[list-item]
        usage_limits=limits,
    )
    events = [e async for e in engine.stream_response("Where is the invented topic discussed?", ())]
    answer = "".join(e.content for e in events if isinstance(e, TextDelta))
    assert answer == "This lecture does not cover that topic."
    assert 0 < len(searches) <= 4


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Where does the lecturer talk about the next session?", "en"),
        ("  awards", "en"),
        ("final project grading", "en"),
        ("次の授業では何を説明しますか？", "ja"),
        ("EDAについて", "ja"),
        ("¿Qué dice el profesor sobre la siguiente clase?", "es"),
        ("Comment soumettre le devoir ?", "fr"),
        ("ما هي الجوائز للطلاب؟", "ar"),
        ("पुरस्कार क्या हैं?", "hi"),
        ("What does the term 「架空の用語」 mean?", "en"),
        ("12345", None),
    ],
)
def test_detect_question_language(question: str, expected: str | None) -> None:
    assert detect_language(question) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "language", "answer"),
    [
        ("What is the invented topic?", "English", "The invented topic is about growing trees."),
        ("架空の話題とは何ですか？", "Japanese", "架空の話題は木を育てることです。"),
        ("¿Qué es el tema inventado?", "Spanish", "El tema inventado es sobre los árboles."),
    ],
)
@pytest.mark.parametrize("use_backup", [False, True])
async def test_both_models_receive_the_question_language(
    question: str, language: str, answer: str, use_backup: bool
) -> None:
    from pydantic_ai.exceptions import ModelHTTPError

    seen: list[tuple[str, str]] = []

    def make(name: str, fail: bool) -> FunctionModel:
        async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:  # noqa: ARG001
            seen.append((name, info.instructions or ""))
            if fail:
                raise ModelHTTPError(status_code=429, model_name=name, body="busy")
            yield answer

        return FunctionModel(stream_function=stream, model_name=name)

    backup = make("backup", False)
    model = ChatPolicyModel(
        BackupModel(make("main", use_backup), backup),
        UsageLimits(request_limit=10, tool_calls_limit=6),
        backup=backup,
    )
    engine = PydanticAIChatEngine(model=model)
    events = [e async for e in engine.stream_response(question, ())]
    assert "".join(e.content for e in events if isinstance(e, TextDelta)) == answer
    assert seen
    assert all(f"Required answer language: {language}." in instructions for _, instructions in seen)
    assert seen[-1][0] == ("backup" if use_backup else "main")


@pytest.mark.asyncio
@pytest.mark.parametrize("question", ["What is the invented topic?", "  awards"])
async def test_wrong_language_answer_is_corrected_by_backup(question: str) -> None:
    async def main(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:  # noqa: ARG001
        yield "架空の話題は木を育てることについて説明しています。"

    async def backup(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:  # noqa: ARG001
        assert messages
        yield "The invented topic is about growing trees."

    backup_model = FunctionModel(stream_function=backup, model_name="backup")
    model = ChatPolicyModel(
        FunctionModel(stream_function=main, model_name="main"),
        UsageLimits(request_limit=10, tool_calls_limit=6),
        backup=backup_model,
    )
    engine = PydanticAIChatEngine(model=model)
    events = [e async for e in engine.stream_response(question, ())]
    assert "".join(e.content for e in events if isinstance(e, TextDelta)) == (
        "The invented topic is about growing trees."
    )
