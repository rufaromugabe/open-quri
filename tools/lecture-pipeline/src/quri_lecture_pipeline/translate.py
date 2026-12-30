"""Text-only translation with Gemini Flash (AI Studio, with a Vertex AI fallback) or mock mode.

Environment:
  GEMINI_API_KEY                 AI Studio key (primary)
  QURI_GEMINI_MODEL              AI Studio model (default gemini-2.5-flash)
  QURI_TRANSLATE_BACKEND         auto (default), ai-studio or vertex
  VERTEX_SA_JSON                 Vertex service-account JSON (or GOOGLE_APPLICATION_CREDENTIALS)
  GOOGLE_CLOUD_PROJECT           Vertex project (default: the service account's project)
  QURI_VERTEX_LOCATION           Vertex location (default global)
  QURI_VERTEX_MODEL              Vertex model (default gemini-3-flash-preview)
  QURI_TRANSLATE_BATCH           cues per request (default 60)
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from .cache import digest_of, read_json, write_json
from .speech import clean_spoken_text
from .vtt import TimedCue

LOCALE_NAMES: dict[str, str] = {
    "ja": "Japanese",
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "ar": "Arabic",
    "hi": "Hindi",
    "de": "German",
    "it": "Italian",
    "ko": "Korean",
    "pt": "Portuguese",
    "zh": "Chinese",
}


@dataclass(frozen=True)
class TranslationConfig:
    """Configuration for multi-language slide-grounded translation."""

    provider_mode: str = "mock"
    gemini_model: str = "gemini-2.5-flash"
    source_locale: str = "ja"
    cache_dir: Path | None = None


def build_translation_prompt(
    cues: list[TimedCue],
    *,
    source_locale: str,
    target_locale: str,
    glossary: dict[str, str] | None = None,
    slide_context: dict[int, str] | None = None,
    context_before: list[TimedCue] | None = None,
) -> str:
    """Build a slide-grounded context-v5 translation prompt for any target locale."""
    target_name = LOCALE_NAMES.get(target_locale, target_locale)
    source_name = LOCALE_NAMES.get(source_locale, source_locale)
    glossary_block = ""
    if glossary:
        pairs = "\n".join(f"- {k} => {v}" for k, v in glossary.items())
        glossary_block = f"\nSlide glossary (keep terminology consistent):\n{pairs}\n"

    if slide_context:
        slides = "\n".join(
            f"- Slide {page}: {text}" for page, text in sorted(slide_context.items())
        )
        glossary_block += (
            f"\nSlide text shown during these lines (for terminology only):\n{slides}\n"
        )
    if context_before:
        before = "\n".join(c.text for c in context_before)
        glossary_block += f"\nPreceding context (do not translate):\n{before}\n"

    numbered = "\n".join(
        f"[{i}] ({c.speaker}, {c.duration:.1f}s) {c.text}" for i, c in enumerate(cues)
    )
    return (
        f"You are translating a university AI engineering lecture from {source_name} "
        f"into natural spoken {target_name} for dubbed audio and synced captions.\n"
        f"Preserve all technical terms, numbers, and complete meaning. "
        f"Avoid snake_case identifiers in spoken output. Each line shows how long the speaker "
        f"talked; phrase it concisely enough to be spoken naturally in about that time.{glossary_block}\n"
        f"Return a JSON array of strings with exactly {len(cues)} elements.\n\n"
        f"{numbered}"
    )


def translate_cues(
    cues: list[TimedCue],
    *,
    target_locale: str,
    config: TranslationConfig | None = None,
    glossary: dict[str, str] | None = None,
    slide_pages: list[int | None] | None = None,
    slide_texts: dict[int, str] | None = None,
) -> list[str]:
    """Translate cues into target_locale using mock mode or live Gemini Flash."""
    cfg = config or TranslationConfig(provider_mode=os.environ.get("PROVIDER_MODE", "mock"))
    if target_locale == cfg.source_locale:
        return [c.text for c in cues]

    if cfg.provider_mode == "mock":
        return [clean_spoken_text(f"[{target_locale}] {c.text}") for c in cues]

    if cfg.provider_mode == "gemini":
        gemini = GeminiClient(cfg.gemini_model)
        size = max(1, int(os.environ.get("QURI_TRANSLATE_BATCH") or "60"))
        out: list[str] = []
        total = (len(cues) + size - 1) // size
        for start in range(0, len(cues), size):
            batch = cues[start : start + size]
            context: dict[int, str] = {}
            if slide_pages and slide_texts:
                for page in slide_pages[start : start + size]:
                    if page and slide_texts.get(page) and len(context) < 8:
                        context[page] = slide_texts[page][:400]
            out.extend(
                _translate_batch(
                    gemini,
                    batch,
                    target_locale=target_locale,
                    cfg=cfg,
                    glossary=glossary,
                    slide_context=context,
                    context_before=cues[max(0, start - 3) : start],
                )
            )
            print(
                f"  translated {target_locale}: batch {start // size + 1}/{total}",
                file=sys.stderr,
                flush=True,
            )
        return out

    raise ValueError(f"Unsupported provider_mode: {cfg.provider_mode}")


class TranslationError(RuntimeError):
    pass


_FALLBACK_STATUS = {401, 402, 403, 429}
_FATAL_STATUS = {400, 401, 402, 403, 404}


def vertex_configured() -> bool:
    if os.environ.get("VERTEX_SA_JSON"):
        return True
    path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    return bool(path and Path(path).is_file())


def translation_backend() -> str:
    return (os.environ.get("QURI_TRANSLATE_BACKEND") or "auto").strip().lower()


def _service_account() -> dict:
    raw = os.environ.get("VERTEX_SA_JSON")
    if not raw:
        path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        if not path:
            raise TranslationError(
                "Vertex AI needs VERTEX_SA_JSON or GOOGLE_APPLICATION_CREDENTIALS."
            )
        raw = Path(path).read_text(encoding="utf-8")
    try:
        info = json.loads(raw)
    except json.JSONDecodeError:
        raise TranslationError("Vertex service-account credentials are not valid JSON.") from None
    if not info.get("client_email") or not info.get("private_key"):
        raise TranslationError("Vertex credentials must be a service-account key.")
    return info


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _signed_assertion(info: dict) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    now = int(time.time())
    header = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64(
        json.dumps(
            {
                "iss": info["client_email"],
                "scope": "https://www.googleapis.com/auth/cloud-platform",
                "aud": "https://oauth2.googleapis.com/token",
                "iat": now,
                "exp": now + 3600,
            }
        ).encode()
    )
    key = serialization.load_pem_private_key(info["private_key"].encode(), password=None)
    signing = f"{header}.{claims}"
    signature = key.sign(signing.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing}.{_b64(signature)}"


def _response_text(payload: dict) -> str:
    parts = payload["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


# gemini-2.5-flash is no longer served to every Vertex project (404), so the
# Vertex fallback uses a current Flash model unless QURI_VERTEX_MODEL is set.
DEFAULT_VERTEX_MODEL = "gemini-3-flash-preview"


class GeminiClient:
    """AI Studio first; falls back to Vertex AI when AI Studio is unavailable."""

    def __init__(self, model: str = "gemini-2.5-flash") -> None:
        backend = translation_backend()
        if backend not in ("auto", "ai-studio", "vertex"):
            raise TranslationError("QURI_TRANSLATE_BACKEND must be auto, ai-studio or vertex.")
        self.model = os.environ.get("QURI_GEMINI_MODEL") or model
        self.vertex_model = os.environ.get("QURI_VERTEX_MODEL") or DEFAULT_VERTEX_MODEL
        self._allow_fallback = backend == "auto" and vertex_configured()
        has_key = bool(os.environ.get("GEMINI_API_KEY"))
        if backend == "vertex" or (not has_key and self._allow_fallback):
            if not vertex_configured():
                raise TranslationError(
                    "Vertex AI needs VERTEX_SA_JSON or GOOGLE_APPLICATION_CREDENTIALS."
                )
            self.backend = "vertex"
        elif has_key:
            self.backend = "ai-studio"
        else:
            raise TranslationError(
                "GEMINI_API_KEY is required when PROVIDER_MODE=gemini "
                "(or VERTEX_SA_JSON for Vertex AI)."
            )
        self._token: str | None = None
        self._token_expiry = 0.0

    def _post(self, url: str, headers: dict[str, str], prompt: str) -> httpx.Response:
        return httpx.post(
            url,
            headers=headers,
            json={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=300.0,
        )

    def _bearer(self, info: dict) -> str:
        if self._token and time.time() < self._token_expiry:
            return self._token
        response = httpx.post(
            "https://oauth2.googleapis.com/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": _signed_assertion(info),
            },
            timeout=60.0,
        )
        if not response.is_success:
            raise TranslationError(f"Vertex AI authentication failed ({response.status_code}).")
        body = response.json()
        self._token = body["access_token"]
        self._token_expiry = time.time() + float(body.get("expires_in") or 3600) - 120
        return self._token

    def _vertex(self, prompt: str) -> httpx.Response:
        info = _service_account()
        project = os.environ.get("GOOGLE_CLOUD_PROJECT") or info.get("project_id")
        if not project:
            raise TranslationError("Set GOOGLE_CLOUD_PROJECT for Vertex AI.")
        location = os.environ.get("QURI_VERTEX_LOCATION") or "global"
        host = (
            "aiplatform.googleapis.com"
            if location == "global"
            else f"{location}-aiplatform.googleapis.com"
        )
        url = (
            f"https://{host}/v1/projects/{project}/locations/{location}/"
            f"publishers/google/models/{self.vertex_model}:generateContent"
        )
        return self._post(url, {"Authorization": f"Bearer {self._bearer(info)}"}, prompt)

    def generate(self, prompt: str) -> str:
        if self.backend == "ai-studio":
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model}:generateContent"
            )
            response = self._post(url, {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, prompt)
            if response.status_code in _FALLBACK_STATUS and self._allow_fallback:
                print(
                    f"AI Studio returned {response.status_code}; falling back to Vertex AI.",
                    file=sys.stderr,
                )
                self.backend = "vertex"
                response = self._vertex(prompt)
        else:
            response = self._vertex(prompt)
        response.raise_for_status()
        return _response_text(response.json())


def _parse_lines(raw: str, expected: int) -> list[str] | None:
    out = json.loads(raw)
    if isinstance(out, dict):
        out = next((v for v in out.values() if isinstance(v, list)), out)
    if not isinstance(out, list) or len(out) != expected:
        return None
    return [clean_spoken_text(str(item)) for item in out]


def _translate_batch(
    gemini: GeminiClient,
    batch: list[TimedCue],
    *,
    target_locale: str,
    cfg: TranslationConfig,
    glossary: dict[str, str] | None,
    slide_context: dict[int, str],
    context_before: list[TimedCue],
) -> list[str]:
    prompt = build_translation_prompt(
        batch,
        source_locale=cfg.source_locale,
        target_locale=target_locale,
        glossary=glossary,
        slide_context=slide_context,
        context_before=context_before,
    )
    cache = None
    if cfg.cache_dir is not None:
        key = digest_of([prompt, gemini.model, gemini.vertex_model])
        cache = cfg.cache_dir / f"{target_locale}-{key}.json"
        cached = read_json(cache)
        if isinstance(cached, list) and len(cached) == len(batch):
            return cached
    last: Exception | None = None
    for attempt in range(4):
        try:
            result = _parse_lines(gemini.generate(prompt), len(batch))
            if result is not None:
                if cache is not None:
                    write_json(cache, result)
                return result
            last = TranslationError("Translation output length mismatch")
            if attempt >= 1:
                break
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in _FATAL_STATUS:
                raise TranslationError(
                    f"Gemini ({gemini.backend}) returned HTTP {status}."
                ) from None
            last = exc
        except (httpx.TransportError, json.JSONDecodeError, KeyError, IndexError) as exc:
            last = exc
        if attempt < 3:
            time.sleep(3 * (attempt + 1))
    if len(batch) > 1 and not isinstance(last, httpx.HTTPError):
        mid = len(batch) // 2
        common = {
            "target_locale": target_locale,
            "cfg": cfg,
            "glossary": glossary,
            "slide_context": slide_context,
        }
        return _translate_batch(
            gemini, batch[:mid], context_before=context_before, **common
        ) + _translate_batch(
            gemini, batch[mid:], context_before=batch[max(0, mid - 3) : mid], **common
        )
    raise TranslationError(f"Translation to {target_locale} failed: {last}")
