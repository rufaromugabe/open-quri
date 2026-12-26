"""Slide-grounded context translation supporting mock, Gemini Flash, and Bedrock providers."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

import httpx

from .speech import clean_spoken_text
from .vtt import TimedCue

LOCALE_NAMES: dict[str, str] = {
    "ja": "Japanese",
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "ar": "Arabic",
    "hi": "Hindi",
}


@dataclass(frozen=True)
class TranslationConfig:
    """Configuration for multi-language slide-grounded translation."""

    provider_mode: str = "mock"
    gemini_model: str = "gemini-2.5-flash"
    source_locale: str = "ja"


def build_translation_prompt(
    cues: list[TimedCue],
    *,
    source_locale: str,
    target_locale: str,
    glossary: dict[str, str] | None = None,
) -> str:
    """Build a slide-grounded context-v5 translation prompt for any target locale."""
    target_name = LOCALE_NAMES.get(target_locale, target_locale)
    source_name = LOCALE_NAMES.get(source_locale, source_locale)
    glossary_block = ""
    if glossary:
        pairs = "\n".join(f"- {k} => {v}" for k, v in glossary.items())
        glossary_block = f"\nSlide glossary (keep terminology consistent):\n{pairs}\n"

    numbered = "\n".join(f"[{i}] ({c.speaker}) {c.text}" for i, c in enumerate(cues))
    return (
        f"You are translating a university AI engineering lecture from {source_name} "
        f"into natural spoken {target_name} for dubbed audio and synced captions.\n"
        f"Preserve all technical terms, numbers, and complete meaning. "
        f"Avoid snake_case identifiers in spoken output.{glossary_block}\n"
        f"Return a JSON array of strings with exactly {len(cues)} elements.\n\n"
        f"{numbered}"
    )


def translate_cues(
    cues: list[TimedCue],
    *,
    target_locale: str,
    config: TranslationConfig | None = None,
    glossary: dict[str, str] | None = None,
) -> list[str]:
    """Translate cues into target_locale using mock mode or live Gemini Flash API."""
    cfg = config or TranslationConfig(provider_mode=os.environ.get("PROVIDER_MODE", "mock"))
    if target_locale == cfg.source_locale:
        return [c.text for c in cues]

    if cfg.provider_mode == "mock":
        return [clean_spoken_text(f"[{target_locale}] {c.text}") for c in cues]

    if cfg.provider_mode == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is required when PROVIDER_MODE=gemini")
        prompt = build_translation_prompt(
            cues,
            source_locale=cfg.source_locale,
            target_locale=target_locale,
            glossary=glossary,
        )
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{cfg.gemini_model}:generateContent"
        )
        resp = httpx.post(
            url,
            params={"key": api_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=120.0,
        )
        resp.raise_for_status()
        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        translated = json.loads(raw_text)
        if not isinstance(translated, list) or len(translated) != len(cues):
            raise RuntimeError("Translation output length mismatch")
        return [clean_spoken_text(str(item)) for item in translated]

    raise ValueError(f"Unsupported provider_mode: {cfg.provider_mode}")
