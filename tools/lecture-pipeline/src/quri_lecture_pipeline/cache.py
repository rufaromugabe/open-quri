"""On-disk stage cache so a retried dub never repeats a finished step."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any


def cache_dir_for(out: Path) -> Path:
    """Work/cache folder beside the bundle, outside the folder the bundle itself serves."""
    root = os.environ.get("QURI_DUB_CACHE")
    resolved = out.resolve()
    if root:
        base = Path(root)
    elif resolved.parent.parent.name == "recordings":
        # Keep voice references and intermediates out of the statically served recordings tree.
        base = resolved.parent.parent.parent / ".dub-cache"
    else:
        base = resolved.parent / ".dub-cache"
    key = hashlib.sha256(str(out.resolve()).encode()).hexdigest()[:8]
    return base / f"{out.resolve().name}-{key}"


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def digest_of(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def read_json(path: Path) -> Any | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
