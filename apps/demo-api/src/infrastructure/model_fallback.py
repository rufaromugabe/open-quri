"""Try a backup model for one failed model call, without redoing the answer's searches.

Each model request inside an answer (the searches and the final reply) goes through
this wrapper. If the main model returns 429/5xx or an empty reply, the same request,
with the tool results already gathered, is sent to the backup model right away.
The backup is only used for that call; the next call starts with the main model again.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models import (
    CompletedStreamedResponse,
    Model,
    ModelRequestParameters,
    StreamedResponse,
)
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings

logger = logging.getLogger(__name__)

_RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class EmptyModelReply(ModelAPIError):
    """The model answered with neither text nor a tool call."""


def is_empty_response(response: ModelResponse) -> bool:
    for part in response.parts:
        if isinstance(part, ToolCallPart):
            return False
        if isinstance(part, TextPart) and part.content.strip():
            return False
    return True


def _switchable(exc: BaseException) -> bool:
    if isinstance(exc, EmptyModelReply):
        return True
    if isinstance(exc, ModelHTTPError):
        return exc.status_code in _RETRY_STATUS
    return isinstance(exc, ModelAPIError)


class BackupModel(WrapperModel):
    """Wraps the main model and retries a failed call once on the backup model."""

    def __init__(self, wrapped: Model, backup: Model):
        super().__init__(wrapped)
        self.backup = backup

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        try:
            response = await self.wrapped.request(
                messages, model_settings, model_request_parameters
            )
            if is_empty_response(response):
                raise EmptyModelReply(self.wrapped.model_name, "empty model reply")
        except Exception as exc:
            if not _switchable(exc):
                raise
            logger.warning(
                "chat model %s failed (%s: %s); retrying this call on %s",
                self.wrapped.model_name,
                type(exc).__name__,
                str(exc)[:120],
                self.backup.model_name,
            )
            response = await self.backup.request(messages, model_settings, model_request_parameters)
            if is_empty_response(response):
                raise EmptyModelReply(self.backup.model_name, "empty model reply") from None
        _log_answer(response)
        return response

    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: Any = None,
    ) -> AsyncGenerator[StreamedResponse]:
        # Buffer the whole reply before handing it on, so an empty reply or a failure
        # part-way through the stream can still be retried on the backup model.
        try:
            response, events = await _drain(
                self.wrapped, messages, model_settings, model_request_parameters, run_context
            )
            if is_empty_response(response):
                raise EmptyModelReply(self.wrapped.model_name, "empty model reply")
        except Exception as exc:
            if not _switchable(exc):
                raise
            logger.warning(
                "chat model %s failed (%s: %s); retrying this call on %s",
                self.wrapped.model_name,
                type(exc).__name__,
                str(exc)[:120],
                self.backup.model_name,
            )
            response, events = await _drain(
                self.backup, messages, model_settings, model_request_parameters, run_context
            )
            if is_empty_response(response):
                raise EmptyModelReply(self.backup.model_name, "empty model reply") from None
        _log_answer(response)
        yield CompletedStreamedResponse(
            response,
            model_request_parameters=model_request_parameters,
            replay_events=events or True,
        )


async def _drain(
    model: Model,
    messages: list[ModelMessage],
    model_settings: ModelSettings | None,
    model_request_parameters: ModelRequestParameters,
    run_context: Any,
) -> tuple[ModelResponse, list[Any]]:
    async with model.request_stream(
        messages, model_settings, model_request_parameters, run_context
    ) as stream:
        events = [event async for event in stream]
        return stream.get(), events


def _log_answer(response: ModelResponse) -> None:
    if any(isinstance(p, TextPart) and p.content.strip() for p in response.parts):
        logger.warning("chat answer model: %s", response.model_name or "unknown")
        tools = [p.tool_name for p in response.parts if isinstance(p, ToolCallPart)]
        if tools:
            logger.warning(
                "chat text accompanied by tool calls: %s",
                ", ".join(
                    t
                    if t in ("keyword_search", "vector_search", "record_answer_basis")
                    else "other"
                    for t in tools
                ),
            )
