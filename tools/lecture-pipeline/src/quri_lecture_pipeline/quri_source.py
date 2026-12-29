"""Discover a lecture's video link (Zoom, YouTube, Vimeo, direct file) and slide PDFs from the OpenQuri student API.

Speaks the same contract on demo-api and live Quri:

- GET /v1/courses/{course_slug}/lectures/{lecture_slug}/materials -> MaterialListItem[]
  (links expose external_url; the selected language version is document)
- GET /v1/materials/{material_id} -> MaterialDetail (source_uri, content_url, document)
- GET /v1/documents/{document_id} -> MaterialDocumentDetail (one language version)
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

import httpx

ZOOM_RECORDING_RE = re.compile(
    r"^https?://(?:[\w-]+\.)*zoom\.us/rec(?:ording)?/(?:share|play|download)/",
    re.IGNORECASE,
)
SLIDE_TITLE_RE = re.compile(r"slide|スライド|diapositiv|شريحة|شرائح|स्लाइड", re.IGNORECASE)
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_VIDEO_KEYS = (
    "viewMp4WithshareUrl",
    "viewMp4WithShareUrl",
    "viewWithShareMp4Url",
    "speakerViewMp4Url",
    "shareMp4Url",
    "viewMp4Url",
    "mp4Url",
)


class QuriSourceError(RuntimeError):
    """Discovery failed with an actionable message."""


@dataclass
class SlideDocument:
    locale: str
    document_id: str | None
    content_url: str | None

    @property
    def reference(self) -> str | None:
        """Prefer the stable Quri document id; fall back to the (possibly signed) URL."""
        return self.document_id or self.content_url


@dataclass
class QuriLectureSources:
    course_slug: str
    lecture_slug: str
    source_locale: str
    zoom_url: str | None = None
    zoom_material_id: str | None = None
    video_url: str | None = None
    video_material_id: str | None = None
    video_provider: str | None = None
    slide_material_id: str | None = None
    slide_documents: dict[str, SlideDocument] = field(default_factory=dict)

    @property
    def primary_slides(self) -> SlideDocument | None:
        if self.source_locale in self.slide_documents:
            return self.slide_documents[self.source_locale]
        return next(iter(self.slide_documents.values()), None)

    def recording_slide_documents(self) -> dict[str, str]:
        return {
            locale: doc.reference
            for locale, doc in sorted(self.slide_documents.items())
            if doc.reference
        }


def is_zoom_recording_url(url: object) -> bool:
    return isinstance(url, str) and bool(ZOOM_RECORDING_RE.match(url.strip()))


def redact_zoom_url(url: str) -> str:
    return re.sub(r"([?&]pwd=)[^&\s]+", r"\1***", url or "")


def build_auth_headers(token: str | None = None, cookie: str | None = None) -> dict[str, str]:
    """Bearer token (live Quri) and/or session cookie; both optional for demo-api."""
    token = token or os.environ.get("QURI_API_TOKEN") or None
    headers: dict[str, str] = {"Accept": "application/json"}
    if token:
        if token.lower().startswith("cookie:"):
            cookie = cookie or token.split(":", 1)[1].strip()
        else:
            headers["Authorization"] = f"Bearer {token}"
    if cookie:
        headers["Cookie"] = cookie
    return headers


class QuriClient:
    """Thin read-only client for the OpenQuri student materials API."""

    def __init__(
        self,
        api_base: str,
        *,
        token: str | None = None,
        cookie: str | None = None,
        client: Any | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.api_base = api_base.rstrip("/")
        self._headers = build_auth_headers(token, cookie)
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout, follow_redirects=True)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> QuriClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _url(self, path_or_url: str) -> str:
        return urljoin(self.api_base + "/", path_or_url)

    def _same_origin(self, url: str) -> bool:
        a, b = urlparse(url), urlparse(self.api_base)
        return (a.scheme, a.netloc) == (b.scheme, b.netloc)

    def get_json(self, path: str) -> Any:
        try:
            response = self._client.get(self._url(path), headers=self._headers)
        except httpx.HTTPError as exc:
            raise QuriSourceError(
                f"Could not reach Quri API at {self.api_base} ({exc.__class__.__name__})."
            ) from exc
        if response.status_code in (401, 403):
            raise QuriSourceError(
                f"Quri API returned HTTP {response.status_code} for {path}. "
                "Pass --quri-token (or QURI_API_TOKEN) / --quri-cookie for live Quri."
            )
        if response.status_code == 404:
            raise QuriSourceError(f"Quri API returned 404 for {path}. Check --course/--lecture.")
        if response.status_code >= 400:
            raise QuriSourceError(f"Quri API returned HTTP {response.status_code} for {path}.")
        return response.json()

    def get_json_optional(self, path: str) -> Any | None:
        try:
            response = self._client.get(self._url(path), headers=self._headers)
        except httpx.HTTPError as exc:
            raise QuriSourceError(
                f"Could not reach Quri API at {self.api_base} ({exc.__class__.__name__})."
            ) from exc
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise QuriSourceError(f"Quri API returned HTTP {response.status_code} for {path}.")
        return response.json()

    def download(self, url: str) -> bytes:
        absolute = self._url(url)
        headers = dict(self._headers) if self._same_origin(absolute) else {}
        response = self._client.get(absolute, headers=headers)
        if response.status_code >= 400:
            raise QuriSourceError(f"Could not download slide PDF (HTTP {response.status_code}).")
        return response.content


def _doc_locale(item: dict[str, Any]) -> str | None:
    document = item.get("document")
    if isinstance(document, dict) and isinstance(document.get("locale"), str):
        return document["locale"]
    return None


def _doc_id(item: dict[str, Any]) -> str | None:
    document = item.get("document")
    if isinstance(document, dict) and isinstance(document.get("id"), str):
        return document["id"]
    return None


def _link_candidates(item: dict[str, Any]) -> list[str]:
    values = [item.get("external_url"), item.get("source_uri"), item.get("content_url")]
    return [v.strip() for v in values if isinstance(v, str)]


def _extra_documents(detail: dict[str, Any]) -> list[dict[str, Any]]:
    """Forward-compatible: use a per-locale documents list if a server exposes one."""
    docs = detail.get("documents")
    return [d for d in docs if isinstance(d, dict)] if isinstance(docs, list) else []


def classify_video_url(url: object, *, allow_generic: bool = True) -> str | None:
    from .video_source import classify_video_url as _classify

    return _classify(url, allow_generic=allow_generic)


def discover_lecture_sources(
    client: QuriClient,
    course_slug: str,
    lecture_slug: str,
    *,
    source_locale: str = "ja",
    locales: list[str] | None = None,
    require_video: bool = True,
) -> QuriLectureSources:
    """Find the video link (Zoom preferred, else YouTube/Vimeo/direct file) and slide documents."""
    listing = client.get_json(f"/v1/courses/{course_slug}/lectures/{lecture_slug}/materials")
    if not isinstance(listing, list):
        raise QuriSourceError("Unexpected lecture materials response (expected a JSON array).")

    result = QuriLectureSources(course_slug, lecture_slug, source_locale)
    pdf_candidates: list[tuple[int, int, dict[str, Any], dict[str, Any]]] = []
    # (priority, order, url, material_id, provider); Zoom wins over other video links.
    video_candidates: list[tuple[int, int, str, str, str]] = []

    for order, item in enumerate(listing):
        if not isinstance(item, dict) or not item.get("id"):
            continue
        material_id = str(item["id"])
        detail = client.get_json_optional(f"/v1/materials/{material_id}") or {}
        merged = {**item, **{k: v for k, v in detail.items() if v is not None}}

        if merged.get("document_type") == "link":
            for candidate in _link_candidates(merged):
                provider = classify_video_url(candidate, allow_generic=False)
                if provider is not None:
                    priority = 0 if provider == "zoom" else 1
                    video_candidates.append((priority, order, candidate, material_id, provider))
                    break
            continue

        if merged.get("document_type") == "file" and merged.get("file_type") == "pdf":
            title = str(merged.get("title") or "")
            score = 1 if SLIDE_TITLE_RE.search(title) else 0
            pdf_candidates.append((score, -order, item, detail or item))

    if video_candidates:
        _, _, url, material_id, provider = min(video_candidates, key=lambda c: (c[0], c[1]))
        result.video_url = url
        result.video_material_id = material_id
        result.video_provider = provider
        if provider == "zoom":
            result.zoom_url = url
            result.zoom_material_id = material_id

    if pdf_candidates:
        pdf_candidates.sort(key=lambda c: (c[0], c[1]), reverse=True)
        _, _, item, detail = pdf_candidates[0]
        result.slide_material_id = str(item["id"])
        _collect_slide_documents(client, result, item, detail, locales or [])

    if require_video and result.video_url is None:
        raise QuriSourceError(
            f"No Zoom recording link or other video link found in materials of "
            f"{course_slug}/{lecture_slug}. Expected a link material pointing to a Zoom cloud "
            "recording (zoom.us/rec/share/...), YouTube, Vimeo, or a direct video file "
            "(.mp4/.m4v/.mov/.webm/.mkv)."
        )
    return result


def _collect_slide_documents(
    client: QuriClient,
    result: QuriLectureSources,
    item: dict[str, Any],
    detail: dict[str, Any],
    locales: list[str],
) -> None:
    material_id = str(item["id"])

    def add(locale: str | None, document_id: str | None, content_url: str | None) -> None:
        key = locale or result.source_locale
        existing = result.slide_documents.get(key)
        if existing is not None:
            existing.document_id = existing.document_id or document_id
            existing.content_url = existing.content_url or content_url
            return
        result.slide_documents[key] = SlideDocument(key, document_id, content_url)

    selected_locale = _doc_locale(detail) or _doc_locale(item)
    selected_id = _doc_id(detail) or _doc_id(item)
    raw_url = detail.get("content_url")
    selected_url = raw_url if isinstance(raw_url, str) else None
    if selected_id or selected_url:
        add(selected_locale, selected_id, selected_url)

    for extra in _extra_documents(detail) + _extra_documents(item):
        locale = extra.get("locale") if isinstance(extra.get("locale"), str) else None
        doc_id = extra.get("id") if isinstance(extra.get("id"), str) else None
        url = extra.get("content_url") if isinstance(extra.get("content_url"), str) else None
        if locale and (doc_id or url):
            add(locale, doc_id, url)

    # OpenQuri reference data gives language versions stable ids "<material_id>-<locale>".
    # Probe each requested locale via getMaterialDocument (no language resolution) and keep hits.
    for locale in dict.fromkeys([result.source_locale, *locales]):
        if locale in result.slide_documents:
            continue
        probe = client.get_json_optional(f"/v1/documents/{material_id}-{locale}")
        if isinstance(probe, dict) and str(probe.get("material_id", material_id)) == material_id:
            url = probe.get("content_url") if isinstance(probe.get("content_url"), str) else None
            add(str(probe.get("locale") or locale), str(probe.get("id") or ""), url or None)

    primary = result.slide_documents.get(result.source_locale)
    if primary and primary.document_id and not primary.content_url:
        doc = client.get_json_optional(f"/v1/documents/{primary.document_id}")
        if isinstance(doc, dict) and isinstance(doc.get("content_url"), str):
            primary.content_url = doc["content_url"]


# ---------------------------------------------------------------------------
# Zoom share-link resolver (player API, same approach as the web player)
# ---------------------------------------------------------------------------


@dataclass
class ZoomDownload:
    video_path: Path | None
    transcript_path: Path | None


def _page_field(html: str, name: str) -> str | None:
    for pattern in (
        rf'"{re.escape(name)}"\s*:\s*"([^"]*)"',
        rf"\b{re.escape(name)}\s*:\s*'([^']*)'",
        rf'\b{re.escape(name)}\s*:\s*"([^"]*)"',
    ):
        match = re.search(pattern, html)
        if match and match.group(1).strip():
            return match.group(1).strip()
    return None


def _pick_video(info: dict[str, Any]) -> str | None:
    for key in _VIDEO_KEYS:
        value = info.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def fetch_zoom_recording(
    zoom_url: str,
    dest: Path,
    *,
    passcode: str | None = None,
    source_locale: str = "ja",
    client: httpx.Client | None = None,
    fetch_transcript: bool = True,
) -> ZoomDownload:
    """Resolve a Zoom cloud share link to MP4 + transcript VTT and save them into dest."""
    if not is_zoom_recording_url(zoom_url):
        raise QuriSourceError("Discovered link is not a Zoom cloud recording URL.")
    passcode = passcode or os.environ.get("ZOOM_PASSCODE") or None
    parsed = urlparse(zoom_url)
    base = f"{parsed.scheme}://{parsed.netloc}/"
    pwd = (parse_qs(parsed.query).get("pwd") or [None])[0]
    dest.mkdir(parents=True, exist_ok=True)
    owns = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=60, headers={"User-Agent": UA})
    try:
        first = http.get(zoom_url)
        if first.status_code in (404, 410):
            raise QuriSourceError("The Zoom share link looks expired or revoked.")
        html = first.text
        page_url = str(first.url)
        if "password_form" in html:
            secret = passcode or pwd
            if not secret:
                raise QuriSourceError(
                    "Zoom asked for a passcode. Use the share link with ?pwd= "
                    "or pass --zoom-passcode."
                )
            check = http.post(
                base + "rec/validate_passwd",
                data={"id": _page_field(html, "fileId") or "", "passwd": secret},
                headers={"Referer": page_url},
            )
            try:
                body = check.json()
            except json.JSONDecodeError:
                body = {}
            if isinstance(body, dict) and body.get("status") in (False, 0, "false"):
                raise QuriSourceError("Zoom rejected the passcode.")
            html = http.get(page_url).text

        if "/rec/share/" in page_url:
            meeting_id = _page_field(html, "meetingId")
            if not meeting_id:
                raise QuriSourceError(
                    "Opened the Zoom share link but found no meeting id "
                    "(the recording may require sign-in)."
                )
            share = http.get(
                f"{base}nws/recording/1.0/play/share-info/{meeting_id}",
                params={"pwd": pwd} if pwd else None,
                headers={"Referer": page_url, "Accept": "application/json"},
            )
            try:
                redirect = share.json()["result"]["redirectUrl"]
            except (KeyError, TypeError, json.JSONDecodeError) as exc:
                raise QuriSourceError(
                    "Zoom did not redirect the share link to the player."
                ) from exc
            play_url = urljoin(base, redirect)
            if pwd and "pwd=" not in play_url:
                play_url += ("&" if "?" in play_url else "?") + urlencode({"pwd": pwd})
            play = http.get(play_url)
            html, page_url = play.text, str(play.url)

        file_id = _page_field(html, "fileId")
        if not file_id:
            raise QuriSourceError("The Zoom player page did not include a file id.")
        params = {"continueMode": "true", "componentName": "rec-play"}
        if pwd:
            params["pwd"] = pwd
        info_resp = http.get(
            f"{base}nws/recording/1.0/play/info/{file_id}",
            params=params,
            headers={"Referer": page_url, "Accept": "application/json"},
        )
        body = info_resp.json()
        info = (
            body.get("result")
            if isinstance(body, dict) and isinstance(body.get("result"), dict)
            else body
        )
        if not isinstance(info, dict):
            raise QuriSourceError("Zoom player API returned an unexpected payload.")

        video_path: Path | None = None
        media = _pick_video(info)
        if media:
            video_path = dest / f"original-{source_locale}.mp4"
            with http.stream("GET", urljoin(base, media), headers={"Referer": page_url}) as stream:
                stream.raise_for_status()
                with video_path.open("wb") as handle:
                    for chunk in stream.iter_bytes(256 * 1024):
                        handle.write(chunk)

        transcript_path: Path | None = None
        vtt_url = info.get("transcriptUrl") if fetch_transcript else None
        if isinstance(vtt_url, str) and vtt_url:
            vtt = http.get(urljoin(base, vtt_url), headers={"Referer": page_url})
            if vtt.status_code < 400 and b"-->" in vtt.content:
                transcript_path = dest / f"zoom-{source_locale}.vtt"
                transcript_path.write_bytes(vtt.content)
        return ZoomDownload(video_path, transcript_path)
    except httpx.HTTPError as exc:
        raise QuriSourceError(f"Could not reach Zoom ({exc.__class__.__name__}).") from exc
    finally:
        if owns:
            http.close()


SYNTHETIC_VTT = """WEBVTT

1
00:00:00.000 --> 00:00:08.000
Speaker: これはモック用の合成された講義の文字起こしです。

2
00:00:08.000 --> 00:00:20.000
Speaker: スライドと字幕の同期を確認するためのサンプルです。
"""


def find_fixture_vtt(fixture_dir: Path | None) -> Path | None:
    if fixture_dir is None or not fixture_dir.is_dir():
        return None
    for name in ("source.vtt", "lecture.vtt", "transcript.vtt"):
        candidate = fixture_dir / name
        if candidate.is_file():
            return candidate
    vtts = sorted(fixture_dir.glob("*.vtt"))
    return vtts[0] if vtts else None
