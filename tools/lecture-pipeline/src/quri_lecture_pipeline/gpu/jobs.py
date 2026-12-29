"""On-disk job folders shared by the Modal web app and GPU workers."""

from __future__ import annotations

import json
import shutil
import time
import uuid
from pathlib import Path

JOBS_ROOT = Path("/jobs")
CHUNK_BYTES = 16 * 1024 * 1024


def new_id() -> str:
    return uuid.uuid4().hex


def valid_id(value: str) -> bool:
    return bool(value) and value.isalnum() and len(value) <= 64


def upload_dir(upload_id: str) -> Path:
    if not valid_id(upload_id):
        raise ValueError("bad upload id")
    return JOBS_ROOT / "uploads" / upload_id


def job_dir(job_id: str) -> Path:
    if not valid_id(job_id):
        raise ValueError("bad job id")
    return JOBS_ROOT / "jobs" / job_id


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def drop_upload_chunks(upload_id: str) -> None:
    folder = upload_dir(upload_id)
    if not folder.exists():
        return
    for part in folder.glob("chunk-*"):
        part.unlink(missing_ok=True)


def assemble_upload(upload_id: str) -> Path:
    folder = upload_dir(upload_id)
    meta = read_json(folder / "meta.json")
    dest = folder / (meta.get("filename") or "audio.bin")
    parts = sorted(folder.glob("chunk-*"))
    if not parts:
        raise FileNotFoundError("upload has no chunks")
    with dest.open("wb") as out:
        for part in parts:
            out.write(part.read_bytes())
    meta["complete"] = True
    meta["bytes"] = dest.stat().st_size
    meta["assembled_at"] = time.time()
    write_json(folder / "meta.json", meta)
    drop_upload_chunks(upload_id)
    return dest


def remove_tree(path: Path) -> bool:
    if not path.exists():
        return False
    shutil.rmtree(path)
    return True


def set_status(job_id: str, **fields) -> dict:
    path = job_dir(job_id) / "status.json"
    current = read_json(path) if path.exists() else {"id": job_id, "created_at": time.time()}
    current.update(fields)
    current["updated_at"] = time.time()
    write_json(path, current)
    return current
