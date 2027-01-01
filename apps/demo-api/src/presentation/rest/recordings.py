"""講義録画 API ルート（ローカル recordings_dir から recording.json を配信）"""

import json
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, status
from py_models import LectureRecording

from src.presentation.rest.media_signing import signed_media_url

router = APIRouter(tags=["lectures"])

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _resolve_media_url(
    raw_url: str,
    *,
    public_base_url: str,
    course_slug: str,
    lecture_slug: str,
) -> str:
    """相対メディアパスを demo-api の静的配信 URL に解決する。"""
    if raw_url.startswith(("http://", "https://", "/")):
        return raw_url
    cleaned = raw_url.lstrip("./")
    base = public_base_url.rstrip("/")
    return f"{base}/static/recordings/{course_slug}/{lecture_slug}/{cleaned}"


def _hls_playlist(raw_url: str, locale: str) -> str:
    """The HLS playlist for one language. Stored metadata may still name the source file."""
    raw = raw_url.split("?", 1)[0].split("#", 1)[0]
    if raw.lower().endswith(".m3u8"):
        return raw_url
    lang = locale.lower() if re.fullmatch(r"[a-zA-Z]{2,3}(-[a-zA-Z0-9]+)?", locale) else "en"
    if raw_url.startswith(("http://", "https://", "/")):
        directory = raw.rsplit("/", 1)[0]
        return f"{directory}/hls/{lang}.m3u8"
    cleaned = raw.lstrip("./")
    directory = cleaned.rsplit("/", 1)[0] + "/" if "/" in cleaned else ""
    return f"{directory}hls/{lang}.m3u8"


@router.get(
    "/v1/courses/{course_slug}/lectures/{lecture_slug}/recording",
    response_model=LectureRecording,
)
async def get_lecture_recording(
    course_slug: str,
    lecture_slug: str,
    request: Request,
) -> LectureRecording:
    """指定された講義の多言語録画メタデータを取得する。"""
    if not _SLUG_RE.match(course_slug) or not _SLUG_RE.match(lecture_slug):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recording not found: {course_slug}/{lecture_slug}",
        )

    settings = request.app.state.settings
    recordings_root = Path(settings.recordings_dir).resolve()
    recording_file = (recordings_root / course_slug / lecture_slug / "recording.json").resolve()
    if not recording_file.is_relative_to(recordings_root) or not recording_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recording not found: {course_slug}/{lecture_slug}",
        )

    payload = json.loads(recording_file.read_text(encoding="utf-8"))
    media = payload.get("media")
    if isinstance(media, dict):
        for locale, track in media.items():
            if isinstance(track, dict) and isinstance(track.get("videoUrl"), str):
                track["videoUrl"] = signed_media_url(
                    _resolve_media_url(
                        _hls_playlist(track["videoUrl"], locale),
                        public_base_url=settings.public_base_url,
                        course_slug=course_slug,
                        lecture_slug=lecture_slug,
                    ),
                    settings=settings,
                    course_slug=course_slug,
                    lecture_slug=lecture_slug,
                )

    # バンドル内の相対スライド PDF（slides-en.pdf など）も静的配信 URL に解決する。
    # document ID（doc-ja など）はそのまま返し、フロントが /v1/documents で解決する。
    slides = payload.get("slides")
    if isinstance(slides, dict) and isinstance(slides.get("documents"), dict):
        for locale, ref in list(slides["documents"].items()):
            if isinstance(ref, str) and ref.lower().endswith(".pdf"):
                slides["documents"][locale] = _resolve_media_url(
                    ref,
                    public_base_url=settings.public_base_url,
                    course_slug=course_slug,
                    lecture_slug=lecture_slug,
                )

    timeline = payload.get("slideTimeline")
    if isinstance(timeline, list):
        for seg in timeline:
            docs = seg.get("documents") if isinstance(seg, dict) else None
            if isinstance(docs, dict):
                for locale, ref in list(docs.items()):
                    if isinstance(ref, str) and ref.lower().endswith(".pdf"):
                        docs[locale] = _resolve_media_url(
                            ref,
                            public_base_url=settings.public_base_url,
                            course_slug=course_slug,
                            lecture_slug=lecture_slug,
                        )

    return LectureRecording.model_validate(payload)
