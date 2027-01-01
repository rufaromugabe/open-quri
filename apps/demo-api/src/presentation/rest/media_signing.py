"""Signed URLs for lecture media served from the private R2 bucket via the media Worker.

MEDIA_BACKEND=r2 turns signing on; anything else (default "local") keeps serving
from the VPS under /static/recordings. The signature sits in the URL path, not the
query string, because the player derives hls/<lang>.m3u8 from the MP4 URL and drops
any query string, and because relative playlist URIs then inherit the signed prefix.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from urllib.parse import urlsplit

_MARKER = "/static/recordings/"


def media_signing_enabled(settings: object) -> bool:
    return (
        str(getattr(settings, "media_backend", "local")).strip().lower() == "r2"
        and bool(str(getattr(settings, "media_base_url", "")).strip())
        and bool(str(getattr(settings, "media_signing_secret", "")).strip())
    )


def sign_lecture(secret: str, expires: int, course_slug: str, lecture_slug: str) -> str:
    message = f"{expires}\n{course_slug}/{lecture_slug}".encode()
    digest = hmac.new(secret.encode(), message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def signed_media_url(
    resolved_url: str,
    *,
    settings: object,
    course_slug: str,
    lecture_slug: str,
    now: float | None = None,
) -> str:
    """Rewrite a local /static/recordings video URL to a signed media URL.

    Returns the input unchanged when signing is off or the URL is not a local
    recording file of this lecture (for example an absolute external URL).
    """
    if not media_signing_enabled(settings):
        return resolved_url
    path = urlsplit(resolved_url).path
    prefix = f"{_MARKER}{course_slug}/{lecture_slug}/"
    index = path.find(prefix)
    if index < 0:
        return resolved_url
    relative = path[index + len(prefix) :]
    if not relative or ".." in relative.split("/"):
        return resolved_url
    ttl = int(getattr(settings, "media_url_ttl_seconds", 43200) or 43200)
    expires = int(time.time() if now is None else now) + max(ttl, 60)
    signature = sign_lecture(str(settings.media_signing_secret), expires, course_slug, lecture_slug)
    base = str(settings.media_base_url).strip().rstrip("/")
    return f"{base}/s/{expires}/{signature}/{course_slug}/{lecture_slug}/{relative}"
