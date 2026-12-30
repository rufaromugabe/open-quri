"""Retry temporary chat failures without showing or saving a partial answer.

The wrapped engine's events are held back until the answer finishes. If the model
call fails temporarily (Vertex 429/503, an empty model reply, a closed connection),
the attempt is thrown away and tried again after a short backoff, within a bounded
total wait. The student only ever sees one complete answer, or one error.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable

from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelHTTPError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)
from quri_chat_core.application.chat_engine_event import ChatEngineEvent, TextDelta
from quri_chat_core.domain.entities.message import Message
from quri_chat_core.domain.value_objects.resolved_scope import ResolvedScope

logger = logging.getLogger(__name__)

_RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class AnswerUnavailableError(Exception):
    """The answer could not be completed after retries."""


def is_temporary(exc: BaseException) -> bool:
    if isinstance(exc, UnexpectedModelBehavior):
        return True
    if isinstance(exc, ModelHTTPError):
        return exc.status_code in _RETRY_STATUS
    if isinstance(exc, ModelAPIError):
        return True
    if isinstance(exc, RuntimeError) and "Event loop is closed" in str(exc):
        return True
    if isinstance(exc, (TimeoutError, ConnectionError, asyncio.TimeoutError)):
        return True
    name = type(exc).__name__
    return name in {
        "ConnectError",
        "ReadError",
        "RemoteProtocolError",
        "ServerDisconnectedError",
        "ClientConnectorError",
    }


def collapse_repeated_answer(text: str) -> str:
    """If the same answer was streamed twice in a row, keep one copy."""
    stripped = text.strip()
    if len(stripped) < 40:
        return text
    half = len(stripped) // 2
    for split in range(max(20, half - 8), min(len(stripped) - 20, half + 9)):
        left = stripped[:split].strip()
        right = stripped[split:].strip()
        if left and left == right:
            return left
    return text


class ReliableChatEngine:
    def __init__(
        self,
        inner: object,
        *,
        max_attempts: int = 4,
        max_wait_s: float = 45.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._inner = inner
        self._max_attempts = max_attempts
        self._max_wait_s = max_wait_s
        self._sleep = sleep

    async def stream_response(
        self,
        message: str,
        history: tuple[Message, ...],
        resolved_scope: ResolvedScope | None = None,
    ) -> AsyncIterator[ChatEngineEvent]:
        started = time.monotonic()
        last_error: BaseException | None = None
        for attempt in range(1, self._max_attempts + 1):
            buffered: list[ChatEngineEvent] = []
            try:
                async for event in self._inner.stream_response(  # type: ignore[attr-defined]
                    message, history, resolved_scope
                ):
                    buffered.append(event)
                text = "".join(e.content for e in buffered if isinstance(e, TextDelta))
                if not text.strip():
                    raise UnexpectedModelBehavior("The model returned an empty answer")
            except Exception as exc:
                last_error = exc
                if not is_temporary(exc) or attempt >= self._max_attempts:
                    break
                delay = min(3.0 * (2 ** (attempt - 1)), 12.0)
                if time.monotonic() - started + delay > self._max_wait_s:
                    break
                logger.warning(
                    "chat retry %d after %s: %s",
                    attempt,
                    type(exc).__name__,
                    str(exc)[:160],
                )
                await self._sleep(delay)
                continue
            if attempt > 1:
                logger.info("chat retry succeeded on attempt %d", attempt)
            for event in _dedupe_events(buffered):
                yield event
            return
        if isinstance(last_error, UsageLimitExceeded):
            # The UI shows its own "could not generate, try again" text for this code.
            raise ModelHTTPError(
                status_code=502,
                model_name="chat",
                body={"error": "answer could not be completed"},
            ) from last_error
        logger.warning(
            "chat answer failed after retries: %s",
            type(last_error).__name__ if last_error else "unknown",
        )
        if last_error is not None:
            raise last_error
        raise AnswerUnavailableError("The answer could not be completed")


def _dedupe_events(events: list[ChatEngineEvent]) -> list[ChatEngineEvent]:
    text = "".join(e.content for e in events if isinstance(e, TextDelta))
    collapsed = collapse_repeated_answer(text)
    if collapsed == text:
        return events
    out: list[ChatEngineEvent] = []
    replaced = False
    for event in events:
        if isinstance(event, TextDelta):
            if not replaced:
                out.append(TextDelta(content=collapsed))
                replaced = True
            continue
        out.append(event)
    return out
