"""Keep chat answers in the language of the question and within the search budget.

This wrapper sits outside the backup-model wrapper, so the same rules apply to both models.
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any

from pydantic_ai.messages import (
    InstructionPart,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models import (
    CompletedStreamedResponse,
    Model,
    ModelRequestParameters,
    StreamedResponse,
)
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

logger = logging.getLogger(__name__)

LANGUAGE_NAMES = {
    "en": "English",
    "ja": "Japanese",
    "es": "Spanish",
    "fr": "French",
    "ar": "Arabic",
    "hi": "Hindi",
    "ko": "Korean",
}

NOT_COVERED = {
    "en": "This lecture does not cover that topic.",
    "ja": "この講義では、そのトピックについて説明していません。",
    "es": "Esta clase no contiene información sobre ese tema.",
    "fr": "Ce cours ne traite pas de ce sujet.",
    "ar": "لا تتناول هذه المحاضرة هذا الموضوع.",
    "hi": "इस व्याख्यान में इस विषय को शामिल नहीं किया गया है।",
    "ko": "This lecture does not cover that topic.",
}

_KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")
_HAN = re.compile(r"[\u3400-\u9fff]")
_HANGUL = re.compile(r"[\uac00-\ud7af]")
_ARABIC = re.compile(r"[\u0600-\u06ff]")
_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
_WORD = re.compile(r"[a-zàâçéèêëîïôùûüñáíóúœ]+", re.I)

_EN = set(
    "the what which who how when where does do did is are was were be this that these those "
    "of to in on for and or about with from can could should would will why tell explain "
    "says said say me my you your there it an a after before lecturer lecture".split()
)
_ES = set(
    "qué que cuál cuáles quien quién cómo como cuándo cuando dónde donde por para del los "
    "las el la un una unos unas es son está están dice dijo profesor profesora sobre "
    "en de se su sus al y o con clase lección explica explicar hay este esta eso "
    "primer primera primeros paso".split()
)
_FR = set(
    "le la les des du un une est sont dans sur avec pour par pas plus que qui quoi "
    "quel quelle quels quelles comment pourquoi quand où ce cette ces cours leçon "
    "explique expliquer professeur dit".split()
)


def detect_language(text: str) -> str | None:
    """Detect the question or answer language without calling a model."""
    # Titles in quotes may be in another language than the question or answer.
    unquoted = re.sub(r'「[^」]*」|『[^』]*』|"[^"\n]*"|“[^”]*”|\x60[^\x60]*\x60', " ", text)
    sample = unquoted if unquoted.strip() else text
    kana = len(_KANA.findall(sample))
    han = len(_HAN.findall(sample))
    hangul = len(_HANGUL.findall(sample))
    arabic = len(_ARABIC.findall(sample))
    devanagari = len(_DEVANAGARI.findall(sample))
    words = [w.lower() for w in _WORD.findall(sample)]
    en = sum(w in _EN and w not in _ES and w not in _FR for w in words)
    es = sum(w in _ES and w not in _EN and w not in _FR for w in words)
    fr = sum(w in _FR and w not in _EN and w not in _ES for w in words)
    es += 2 * len(re.findall(r"[¿¡ñ]", sample.lower()))
    fr += 2 * len(re.findall(r"[çœàèêëîïôùû]", sample.lower()))

    # A few Japanese terms inside another language should not change its language.
    latin_score = en + es + fr
    if arabic >= 2 and arabic > latin_score * 2:
        return "ar"
    if devanagari >= 2 and devanagari > latin_score * 2:
        return "hi"
    if hangul >= 2 and hangul >= kana and hangul > latin_score * 2:
        return "ko"
    if kana >= 2 and kana + han * 0.5 > max(4, latin_score * 1.5):
        return "ja"
    if kana and not words:
        return "ja"
    if en == 0 and es == 0 and fr == 0:
        if kana or (han and (not words or han >= 2)):
            return "ja"
        if words:
            return "en"
        return None
    if es > en and es >= fr:
        return "es"
    if fr > en and fr > es:
        return "fr"
    if en > es and en >= fr:
        return "en"
    if words:
        return "en"
    return None


def _current_turn(messages: list[ModelMessage]) -> tuple[str, list[ModelMessage]]:
    for i in range(len(messages) - 1, -1, -1):
        message = messages[i]
        if isinstance(message, ModelRequest):
            prompts = [
                p.content
                for p in message.parts
                if isinstance(p, UserPromptPart) and isinstance(p.content, str)
            ]
            if prompts:
                return "\n".join(prompts), messages[i:]
    return "", messages


def _calls(response: ModelResponse) -> list[ToolCallPart]:
    return [p for p in response.parts if isinstance(p, ToolCallPart)]


def _text(response: ModelResponse) -> str:
    return "".join(p.content for p in response.parts if isinstance(p, TextPart))


def language_instruction(language: str | None) -> str:
    if language is None:
        return (
            "Write the final answer in the same language as the student's latest question. "
            "Ignore the language of the course, lecture titles and search results."
        )
    name = LANGUAGE_NAMES[language]
    return (
        f"Required answer language: {name}. The student's latest question is in {name}. "
        f"Write the entire final answer, including all headings, in {name}, even when the "
        "course name, lecture transcript or search results are in another language. "
        "You may keep short original terms only alongside their explanation in "
        f"{name}. This overrides any conflicting language cue."
    )


def _add_instruction(
    params: ModelRequestParameters, messages: list[ModelMessage], extra: str
) -> ModelRequestParameters:
    parts = params.instruction_parts
    if parts is None:
        previous = next(
            (
                m.instructions
                for m in reversed(messages)
                if isinstance(m, ModelRequest) and m.instructions
            ),
            None,
        )
        parts = [InstructionPart(content=previous)] if previous else []
    return replace(params, instruction_parts=[*parts, InstructionPart(content=extra)])


def _disable_tools(
    params: ModelRequestParameters, *, allow_basis: bool = False
) -> ModelRequestParameters:
    tools = [t for t in params.function_tools if allow_basis and t.name == "record_answer_basis"]
    return replace(params, function_tools=tools, allow_text_output=True)


class ChatPolicyModel(WrapperModel):
    def __init__(self, wrapped: Model, limits: UsageLimits, backup: Model | None = None):
        super().__init__(wrapped)
        self._limits = limits
        self._backup = backup

    def _usage(self, turn: list[ModelMessage], ctx: Any) -> tuple[int, int]:
        calls = sum(len(_calls(m)) for m in turn if isinstance(m, ModelResponse))
        requests = sum(isinstance(m, ModelResponse) for m in turn)
        if ctx is not None and getattr(ctx, "usage", None) is not None:
            calls = ctx.usage.tool_calls
            requests = ctx.usage.requests
        return calls, requests

    def _prepare(
        self,
        messages: list[ModelMessage],
        params: ModelRequestParameters,
        ctx: Any,
    ) -> tuple[ModelRequestParameters, str | None, int | None, bool]:
        question, turn = _current_turn(messages)
        language = detect_language(question)
        params = _add_instruction(params, messages, language_instruction(language))
        params = _add_instruction(
            params,
            messages,
            "When calling a tool, output only the tool call and do not write answer text. "
            "Write the user-facing answer in a separate final response after the tools return.",
        )
        if any(isinstance(m, ModelResponse) and _text(m).strip() and _calls(m) for m in turn):
            params = _add_instruction(
                params,
                messages,
                "Any text written alongside tool calls for this question will not be shown to "
                "the student. Write one complete answer that stands on its own. Base the final "
                "answer on the sources declared by the latest record_answer_basis call. If your "
                "answer uses different sources and record_answer_basis is available, call it "
                "again with only the sources for the final answer, then write that answer.",
            )

        used, requests = self._usage(turn, ctx)
        total = self._limits.tool_calls_limit
        request_limit = self._limits.request_limit
        declared = any(
            p.tool_name == "record_answer_basis"
            for m in turn
            if isinstance(m, ModelResponse)
            for p in _calls(m)
        )
        near_requests = request_limit is not None and requests >= request_limit - 2
        last_request = request_limit is not None and requests >= request_limit - 1

        if total is None:
            return params, language, None, False

        # Keep one tool call for recording the sources.
        search_exhausted = used >= max(0, total - 1)
        exhausted = search_exhausted or near_requests
        remaining = total - used
        if exhausted:
            allow_basis = remaining > 0 and not declared and not last_request
            params = _disable_tools(params, allow_basis=allow_basis)
            params = _add_instruction(
                params,
                messages,
                "No more searches are available. Do not search again. Write the final answer now "
                "using only the search results already returned for this question. "
                + (
                    "If the results answer the question, record only those sources with "
                    "record_answer_basis and then answer. "
                    if allow_basis
                    else "Do not call any tools. "
                )
                + "If the results do not answer the question, reply only with this sentence: "
                + NOT_COVERED.get(language or "en", NOT_COVERED["en"])
                + " "
                + language_instruction(language),
            )
        return params, language, remaining, exhausted

    async def _stream_once(
        self,
        model: Model,
        messages: list[ModelMessage],
        settings: ModelSettings | None,
        params: ModelRequestParameters,
        ctx: Any,
        streaming: bool,
    ) -> tuple[ModelResponse, list[Any]]:
        if not streaming:
            return await model.request(messages, settings, params), []
        async with model.request_stream(messages, settings, params, ctx) as stream:
            events = [event async for event in stream]
            return stream.get(), events

    async def _run(
        self,
        messages: list[ModelMessage],
        settings: ModelSettings | None,
        original: ModelRequestParameters,
        ctx: Any,
        streaming: bool,
    ) -> tuple[ModelResponse, list[Any]]:
        params, language, remaining, exhausted = self._prepare(messages, original, ctx)
        response, events = await self._stream_once(
            self.wrapped, messages, settings, params, ctx, streaming
        )

        calls = _calls(response)
        total = self._limits.tool_calls_limit
        _, turn = _current_turn(messages)
        used, requests = self._usage(turn, ctx)
        violations = False
        if total is not None and remaining is not None and calls:
            if len(calls) > remaining:
                violations = True
            searches = [c for c in calls if c.tool_name != "record_answer_basis"]
            basis = [c for c in calls if c.tool_name == "record_answer_basis"]
            if exhausted and searches:
                violations = True
            # Don't let searches consume the slot reserved for recording sources.
            if searches and not basis and used + len(calls) > total - 1:
                violations = True
            if searches and basis and used + len(calls) > total:
                violations = True
        request_limit = self._limits.request_limit
        if calls and request_limit is not None and requests >= request_limit - 1:
            violations = True

        if violations:
            logger.warning("chat search budget reached; requesting a final answer")
            final_params = _disable_tools(original)
            final_params = _add_instruction(
                final_params,
                messages,
                "No more searches or tool calls are available. Do not call tools. "
                "Write the final answer now from the search results already returned for this "
                "question. If those results do not answer the question, reply only with this "
                "sentence: "
                + NOT_COVERED.get(language or "en", NOT_COVERED["en"])
                + " "
                + language_instruction(language),
            )
            final_settings: ModelSettings = {**(settings or {})}
            try:
                response, events = await self._stream_once(
                    self.wrapped, messages, final_settings, final_params, ctx, streaming
                )
            except Exception as exc:
                logger.warning(
                    "chat final answer after search budget failed: %s", type(exc).__name__
                )
                response = ModelResponse(parts=[])
            existing_text = _text(response).strip()
            if _calls(response) or not existing_text:
                text = existing_text or NOT_COVERED.get(language or "en", NOT_COVERED["en"])
                response = ModelResponse(
                    parts=[TextPart(content=text)],
                    model_name=response.model_name,
                )
            events = []

        # If the model still answered in another language, ask the backup model for the answer.
        if language and not _calls(response):
            answer_language = detect_language(_text(response))
            if answer_language is not None and answer_language != language:
                logger.warning(
                    "chat answer language mismatch: question=%s answer=%s",
                    language,
                    answer_language,
                )
                corrected = _add_instruction(
                    _disable_tools(params),
                    messages,
                    "Translate or rewrite the following draft answer entirely into "
                    f"{LANGUAGE_NAMES[language]}. Output only the final answer in "
                    f"{LANGUAGE_NAMES[language]}.\n\nDraft:\n" + _text(response),
                )
                target = self._backup if self._backup is not None else self.wrapped
                try:
                    new_response, _ = await self._stream_once(
                        target, messages, settings, corrected, ctx, streaming
                    )
                except Exception as exc:
                    logger.warning("chat language correction failed: %s", type(exc).__name__)
                else:
                    if (
                        _text(new_response).strip()
                        and not _calls(new_response)
                        and detect_language(_text(new_response)) == language
                    ):
                        response = new_response
                        events = []
                        logger.warning("chat answer model: %s", response.model_name or "unknown")
        return response, events

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        response, _ = await self._run(
            messages, model_settings, model_request_parameters, None, False
        )
        return response

    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: Any = None,
    ) -> AsyncGenerator[StreamedResponse]:
        response, events = await self._run(
            messages, model_settings, model_request_parameters, run_context, True
        )
        yield CompletedStreamedResponse(
            response,
            model_request_parameters=model_request_parameters,
            replay_events=events or True,
        )
