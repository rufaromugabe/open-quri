"""HTTPS client for the lecture GPU app (modal_app.py) or a compatible endpoint.

The endpoint is QURI_GPU_ENDPOINT when set, otherwise the `quri-lecture-gpu` app deployed on the
caller's own Modal account. Requests are authorised with QURI_GPU_TOKEN, which is never logged.
"""

from __future__ import annotations

import io
import os
import sys
import tarfile
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from .modal_gpu import DEFAULT_MODAL_CONFIG

APP_NAME = "quri-lecture-gpu"
CHUNK_BYTES = 16 * 1024 * 1024
POLL_SECONDS = 3.0
JOB_TIMEOUT = 2 * 60 * 60
AUDIO_SUFFIXES = {".m4a", ".wav", ".mp3", ".ogg", ".opus", ".aac", ".flac"}
MAX_LECTURE_SPEAKERS = 15
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class GpuError(RuntimeError):
    pass


class GpuJobFailed(GpuError):
    pass


def gpu_token() -> str:
    return (os.environ.get("QURI_GPU_TOKEN") or "").strip()


def modal_login_present() -> bool:
    if os.environ.get("MODAL_TOKEN_ID") and os.environ.get("MODAL_TOKEN_SECRET"):
        return True
    config = Path(os.environ.get("MODAL_CONFIG_PATH") or Path.home() / ".modal.toml")
    return config.is_file()


def resolve_endpoint() -> str:
    """Return the GPU endpoint URL or raise GpuError with the fix."""
    explicit = (os.environ.get("QURI_GPU_ENDPOINT") or "").strip()
    if explicit:
        return explicit.rstrip("/")
    if not modal_login_present():
        raise GpuError(
            "No GPU endpoint. Log in to Modal (modal token new, or MODAL_TOKEN_ID and "
            "MODAL_TOKEN_SECRET) and deploy tools/lecture-pipeline/modal_app.py, or set "
            "QURI_GPU_ENDPOINT."
        )
    try:
        import modal
    except ImportError as exc:
        raise GpuError(
            "The modal package is not installed. Run with `uv run --extra gpu` or set "
            "QURI_GPU_ENDPOINT."
        ) from exc
    app_name = os.environ.get("QURI_GPU_APP") or APP_NAME
    try:
        url = modal.Function.from_name(app_name, "api").get_web_url()
    except Exception as exc:
        raise GpuError(
            f"Could not find the deployed Modal app '{app_name}' ({type(exc).__name__}). "
            "Deploy it with: modal deploy tools/lecture-pipeline/modal_app.py"
        ) from exc
    if not url:
        raise GpuError(f"Modal app '{app_name}' has no web endpoint.")
    return url.rstrip("/")


def _raise(response: httpx.Response, what: str) -> None:
    if response.is_success:
        return
    try:
        detail = str((response.json() or {}).get("error") or "")[:200]
    except Exception:
        detail = (response.text or "")[:200]
    raise GpuError(f"GPU {what} failed ({response.status_code}). {detail}".strip())


def assert_sane_asr_result(result: dict) -> None:
    """Refuse missing or broken diarization before translation or voice cloning."""
    diarizer = str(result.get("diarizer") or "").strip().lower()
    if diarizer != "pyannote":
        raise GpuError(
            f"GPU ASR did not return pyannote diarization (got '{diarizer or 'none'}'). "
            "There is no fallback to Zoom or VTT text."
        )
    segments = result.get("segments") or []
    if not segments:
        raise GpuError("GPU ASR returned no segments.")
    speakers = {str(row.get("speaker")) for row in segments if row.get("speaker")}
    if len(speakers) > MAX_LECTURE_SPEAKERS:
        raise GpuError(
            f"GPU ASR returned {len(speakers)} speakers, which is not plausible for a lecture "
            f"(limit {MAX_LECTURE_SPEAKERS})."
        )


class GpuClient:
    def __init__(
        self,
        endpoint: str | None = None,
        token: str | None = None,
        *,
        client: httpx.Client | None = None,
        poll_seconds: float = POLL_SECONDS,
    ) -> None:
        token = token if token is not None else gpu_token()
        if len(token) < 16:
            raise GpuError("QURI_GPU_TOKEN is missing or shorter than 16 characters.")
        self.endpoint = (endpoint or resolve_endpoint()).rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._owns = client is None
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(connect=20.0, read=300.0, write=300.0, pool=20.0)
        )
        self.poll_seconds = poll_seconds

    def close(self) -> None:
        if self._owns:
            self._client.close()

    def __enter__(self) -> GpuClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        return self._client.request(method, self.endpoint + path, headers=self._headers, **kwargs)

    def _get(self, path: str, what: str) -> httpx.Response:
        last: Exception | None = None
        for attempt in range(4):
            try:
                response = self._request("GET", path)
            except httpx.TransportError as exc:
                last = exc
            else:
                if response.status_code not in RETRYABLE_STATUS:
                    _raise(response, what)
                    return response
                last = GpuError(f"GPU {what} failed ({response.status_code}).")
            if attempt < 3:
                time.sleep(min(8.0, self.poll_seconds * (2**attempt)))
        raise GpuError(f"GPU {what} failed after retries.") from last

    def _delete(self, path: str) -> None:
        try:
            self._request("DELETE", path)
        except httpx.HTTPError:
            return

    def health(self) -> dict:
        response = self._request("GET", "/health", timeout=60.0)
        _raise(response, "health")
        return response.json()

    def upload(self, path: Path) -> str:
        size = path.stat().st_size
        start = self._request("POST", "/v1/uploads", json={"filename": path.name, "bytes": size})
        _raise(start, "upload start")
        body = start.json()
        upload_id = body["upload_id"]
        chunk_bytes = int(body.get("chunk_bytes") or CHUNK_BYTES)
        try:
            with path.open("rb") as handle:
                index = 0
                while data := handle.read(chunk_bytes):
                    put = self._request(
                        "PUT", f"/v1/uploads/{upload_id}/chunks/{index}", content=data
                    )
                    _raise(put, "upload chunk")
                    index += 1
            _raise(self._request("POST", f"/v1/uploads/{upload_id}/complete"), "upload complete")
        except Exception:
            self._delete(f"/v1/uploads/{upload_id}")
            raise
        return upload_id

    def wait(self, job_id: str, kind: str, timeout: float = JOB_TIMEOUT) -> dict:
        deadline = time.monotonic() + timeout
        shown = None
        missing_result = 0
        while True:
            payload = self._get(f"/v1/jobs/{job_id}", "job status").json()
            status = payload.get("status")
            done, total = payload.get("lines_done"), payload.get("lines_total")
            progress = f"{done}/{total}" if total else str(status)
            if progress != shown:
                print(f"  GPU {kind}: {progress}", file=sys.stderr, flush=True)
                shown = progress
            if status == "failed":
                raise GpuJobFailed(payload.get("error") or f"GPU {kind} job failed.")
            if status == "done":
                if kind != "asr" or payload.get("result"):
                    return payload
                missing_result += 1
                if missing_result > 5:
                    raise GpuJobFailed("GPU ASR finished without a result.")
            if time.monotonic() > deadline:
                raise GpuError(f"GPU {kind} job timed out after {int(timeout)} s.")
            time.sleep(self.poll_seconds)

    def _finish(self, job_id: str, uploads: list[str]) -> None:
        self._delete(f"/v1/jobs/{job_id}")
        for upload_id in uploads:
            self._delete(f"/v1/uploads/{upload_id}")

    def _run_job(
        self,
        kind: str,
        start: Callable[[list[str]], str],
        collect: Callable[[str, dict], object],
        pending: dict | None,
        remember: Callable[[dict | None], None] | None,
    ):
        """Run a job, resuming a previously started one so an interrupted run is not paid twice."""
        if pending and pending.get("job_id") and pending.get("endpoint") == self.endpoint:
            job_id, uploads = pending["job_id"], list(pending.get("uploads") or [])
            print(f"  resuming GPU {kind} job", file=sys.stderr, flush=True)
        else:
            uploads = []
            try:
                job_id = start(uploads)
            except Exception:
                for upload_id in uploads:
                    self._delete(f"/v1/uploads/{upload_id}")
                raise
            if remember:
                remember({"job_id": job_id, "uploads": uploads, "endpoint": self.endpoint})
        try:
            payload = self.wait(job_id, kind)
            value = collect(job_id, payload)
        except GpuJobFailed:
            self._finish(job_id, uploads)
            if remember:
                remember(None)
            raise
        except GpuError as exc:
            if not remember or "(404)" in str(exc):
                self._finish(job_id, uploads)
                if remember:
                    remember(None)
            raise
        except Exception:
            if not remember:
                self._finish(job_id, uploads)
            raise
        self._finish(job_id, uploads)
        if remember:
            remember(None)
        return value

    def transcribe(
        self,
        audio: Path,
        language: str,
        *,
        pending: dict | None = None,
        remember: Callable[[dict | None], None] | None = None,
        store: Callable[[dict], None] | None = None,
    ) -> dict:
        if audio.suffix.lower() not in AUDIO_SUFFIXES:
            raise GpuError("GPU ASR needs extracted audio, not the lecture video.")

        def start(uploads: list[str]) -> str:
            uploads.append(self.upload(audio))
            response = self._request(
                "POST", "/v1/asr", json={"upload_id": uploads[0], "language": language}
            )
            _raise(response, "ASR start")
            return response.json()["job_id"]

        def collect(_job_id: str, payload: dict) -> dict:
            result = payload["result"]
            try:
                assert_sane_asr_result(result)
                got = str(result.get("language") or language)
                if got != language:
                    raise GpuError(
                        f"GPU endpoint transcribed '{got}' instead of '{language}'. "
                        "Deploy tools/lecture-pipeline/modal_app.py for other source languages."
                    )
            except GpuError as exc:
                raise GpuJobFailed(str(exc)) from exc
            if store:
                store(result)
            return result

        return self._run_job("asr", start, collect, pending, remember)

    def synthesize(
        self,
        spec: dict,
        source_audio: Path,
        references: dict[str, Path],
        dest_dir: Path,
        *,
        pending: dict | None = None,
        remember: Callable[[dict | None], None] | None = None,
    ) -> int:
        dest_dir.mkdir(parents=True, exist_ok=True)

        def start(uploads: list[str]) -> str:
            source_id = self.upload(source_audio)
            uploads.append(source_id)
            ref_uploads = {}
            for key, path in references.items():
                ref_uploads[key] = self.upload(path)
                uploads.append(ref_uploads[key])
            response = self._request(
                "POST",
                "/v1/tts",
                json={
                    "spec": spec,
                    "ja_upload_id": source_id,
                    "ref_uploads": ref_uploads,
                    "chunk_size": 16,
                    "workers": DEFAULT_MODAL_CONFIG.tts_max_containers,
                },
            )
            _raise(response, "TTS start")
            return response.json()["job_id"]

        def collect(job_id: str, _payload: dict) -> int:
            bundle = self._get(f"/v1/jobs/{job_id}/lines.tar", "TTS bundle")
            return extract_takes(bundle.content, dest_dir, [int(x["idx"]) for x in spec["lines"]])

        return self._run_job("tts", start, collect, pending, remember)


def extract_takes(payload: bytes, dest_dir: Path, indexes: list[int]) -> int:
    wanted = {f"{idx:04d}.wav": idx for idx in indexes}
    found: set[int] = set()
    try:
        archive = tarfile.open(fileobj=io.BytesIO(payload), mode="r:*")
    except tarfile.TarError as exc:
        raise GpuError("GPU TTS bundle was not a tar archive.") from exc
    with archive:
        for member in archive.getmembers():
            name = Path(member.name).name
            if name not in wanted or not member.isfile():
                continue
            handle = archive.extractfile(member)
            data = handle.read() if handle else b""
            if len(data) < 44:
                raise GpuError(f"GPU TTS returned an empty take for line {wanted[name]}.")
            dest = dest_dir / name
            part = dest.with_name(dest.stem + ".part.wav")
            part.write_bytes(data)
            part.replace(dest)
            found.add(wanted[name])
    missing = [idx for idx in indexes if idx not in found]
    if missing:
        raise GpuError(f"GPU TTS bundle was missing line {missing[0]}.")
    return len(found)
