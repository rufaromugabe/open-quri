"""A failed model call is retried on the backup model. Invented replies only."""

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.models.function import AgentInfo, FunctionModel

from src.infrastructure.model_fallback import BackupModel, is_empty_response


def _text_model(name: str, text: str, calls: list[str]) -> FunctionModel:
    def fn(messages, info: AgentInfo) -> ModelResponse:  # noqa: ARG001
        calls.append(name)
        return ModelResponse(parts=[TextPart(content=text)], model_name=name)

    return FunctionModel(fn, model_name=name)


def _failing_model(name: str, calls: list[str], status: int = 429) -> FunctionModel:
    def fn(messages, info: AgentInfo) -> ModelResponse:  # noqa: ARG001
        calls.append(name)
        raise ModelHTTPError(status_code=status, model_name=name, body="busy")

    return FunctionModel(fn, model_name=name)


@pytest.mark.asyncio
async def test_rate_limit_retries_the_same_call_on_the_backup() -> None:
    calls: list[str] = []
    model = BackupModel(
        _failing_model("main-flash", calls),
        _text_model("backup-flash", "backup answer", calls),
    )
    response = await model.request([], None, ModelRequestParameters())
    assert calls == ["main-flash", "backup-flash"]
    assert response.parts[0].content == "backup answer"  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_empty_reply_retries_on_the_backup() -> None:
    calls: list[str] = []
    model = BackupModel(
        _text_model("main-flash", "   ", calls),
        _text_model("backup-flash", "filled in", calls),
    )
    response = await model.request([], None, ModelRequestParameters())
    assert calls == ["main-flash", "backup-flash"]
    assert response.parts[0].content == "filled in"  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_successful_main_model_does_not_call_the_backup() -> None:
    calls: list[str] = []
    model = BackupModel(
        _text_model("main-flash", "main answer", calls),
        _text_model("backup-flash", "backup answer", calls),
    )
    response = await model.request([], None, ModelRequestParameters())
    assert calls == ["main-flash"]
    assert response.parts[0].content == "main answer"  # type: ignore[union-attr]


def test_tool_call_is_not_an_empty_reply() -> None:
    response = ModelResponse(parts=[ToolCallPart(tool_name="keyword_search", args={})])
    assert not is_empty_response(response)
    assert is_empty_response(ModelResponse(parts=[TextPart(content="")]))
