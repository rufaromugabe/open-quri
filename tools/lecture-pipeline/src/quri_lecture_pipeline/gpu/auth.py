"""Bearer-token check for Modal HTTPS endpoints. The secret lives in the environment."""

from __future__ import annotations

import hmac
import os


def expected_token() -> str:
    return (os.environ.get("QURI_GPU_TOKEN") or "").strip()


def token_ok(header: str | None) -> bool:
    expected = expected_token()
    if len(expected) < 16 or not header:
        return False
    raw = header.strip()
    if raw.lower().startswith("bearer "):
        raw = raw[7:].strip()
    if not raw:
        return False
    return hmac.compare_digest(raw.encode(), expected.encode())
