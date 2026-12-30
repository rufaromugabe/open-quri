"""Temporary chat failures are retried without duplicate or partial answers."""

from collections.abc import AsyncIterator

import pytest
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior
from quri_chat_core.application.chat_engine_event import ChatEngineEvent, TextDelta
from quri_chat_core.domain.entities.message import Message
from quri_chat_core.domain.value_objects.resolved_scope import ResolvedScope

from src.infrastructure.reliable_chat import ReliableChatEngine, collapse_repeated_answer


class ScriptedEngine:
    def __init__(self, scripts: list[object]):
        self.scripts = scripts
        self.calls = 0

    async def stream_response(
        self,
        message: str,  # noqa: ARG002
        history: tuple[Message, ...],  # noqa: ARG002
        resolved_scope: ResolvedScope | None = None,  # noqa: ARG002
    ) -> AsyncIterator[ChatEngineEvent]:
        script = self.scripts[self.calls]
        self.calls += 1
        if isinstance(script, Exception):
            yield TextDelta(content="half an answer that should not be shown")
            raise script
        for piece in script:  # type: ignore[union-attr]
            yield TextDelta(content=piece)


async def _collect(engine: ReliableChatEngine) -> str:
    parts: list[str] = []
    async for event in engine.stream_response("invented question", ()):
        if isinstance(event, TextDelta):
            parts.append(event.content)
    return "".join(parts)


async def _no_sleep(_delay: float) -> None:
    return None


async def test_rate_limit_is_retried_and_partial_text_is_not_shown() -> None:
    inner = ScriptedEngine(
        [
            ModelHTTPError(status_code=429, model_name="test", body={"error": "busy"}),
            ["The invented lecture says the rings are ice."],
        ]
    )
    engine = ReliableChatEngine(inner, sleep=_no_sleep)
    text = await _collect(engine)
    assert text == "The invented lecture says the rings are ice."
    assert "half an answer" not in text
    assert inner.calls == 2


async def test_empty_reply_is_retried() -> None:
    inner = ScriptedEngine(
        [
            UnexpectedModelBehavior("Exceeded maximum output retries (1)"),
            ["A complete invented answer about Saturn."],
        ]
    )
    text = await _collect(ReliableChatEngine(inner, sleep=_no_sleep))
    assert text == "A complete invented answer about Saturn."
    assert inner.calls == 2


async def test_closed_event_loop_is_retried() -> None:
    inner = ScriptedEngine(
        [
            RuntimeError("Event loop is closed"),
            ["Recovered invented answer."],
        ]
    )
    text = await _collect(ReliableChatEngine(inner, sleep=_no_sleep))
    assert text == "Recovered invented answer."


async def test_retries_stop_and_raise_the_last_temporary_error() -> None:
    err = ModelHTTPError(status_code=429, model_name="test", body={"error": "busy"})
    inner = ScriptedEngine([err, err, err])
    with pytest.raises(ModelHTTPError):
        await _collect(ReliableChatEngine(inner, sleep=_no_sleep, max_attempts=3))
    assert inner.calls == 3


async def test_repeated_answer_is_collapsed_to_one_copy() -> None:
    answer = "The invented lecture explains that Saturn's rings are made of ice."
    inner = ScriptedEngine([[answer, answer]])
    text = await _collect(ReliableChatEngine(inner, sleep=_no_sleep))
    assert text == answer
    assert collapse_repeated_answer(answer + "\n" + answer) == answer


async def test_blank_success_is_treated_as_failure_and_retried() -> None:
    inner = ScriptedEngine([["   "], ["Now there is an invented answer."]])
    text = await _collect(ReliableChatEngine(inner, sleep=_no_sleep))
    assert text == "Now there is an invented answer."
