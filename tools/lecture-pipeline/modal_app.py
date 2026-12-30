"""Self-contained Modal GPU app for the OpenQuri lecture pipeline.

Cohere Transcribe ASR + pyannote diarization and parallel IndexTTS-2.5 voice cloning.

Deploy with your own Modal account (from tools/lecture-pipeline):
    modal secret create quri-lecture-gpu QURI_GPU_TOKEN=<random 32+ chars> HF_TOKEN=<hf token>
    modal deploy modal_app.py

The local pipeline finds this app through your Modal login. To use an existing compatible
endpoint instead, set QURI_GPU_ENDPOINT and QURI_GPU_TOKEN.
"""

import os
import shutil
import subprocess
import threading
from pathlib import Path

import modal

APP_NAME = "quri-lecture-gpu"
MODEL_DIR = "/models"
JOBS_DIR = "/jobs"
LINES_TAR_DIR = Path("/tmp/quri-tars")
_JOBS_RELOAD_LOCK = threading.Lock()
INDEXTTS_ROOT = "/opt/index-tts"
INDEXTTS_COMMIT = "d9e41aac89fd00b3d71497fddb287b7f24613712"
TTS_WORKERS = 10
ASR_WORKERS = 6
MODEL_CACHE_ENV = {
    "HF_HOME": f"{MODEL_DIR}/hf",
    "HUGGINGFACE_HUB_CACHE": f"{MODEL_DIR}/hf/hub",
    "HF_HUB_CACHE": f"{MODEL_DIR}/hf/hub",
    "TRANSFORMERS_CACHE": f"{MODEL_DIR}/hf/transformers",
    "TORCH_HOME": f"{MODEL_DIR}/torch",
    "XDG_CACHE_HOME": f"{MODEL_DIR}/cache",
}
# Volume mount points must be empty when the container starts.
CLEAR_VOLUME_MOUNTS = f"rm -rf {MODEL_DIR} {JOBS_DIR}"

GPU_HELPERS = Path(__file__).resolve().parent / "src" / "quri_lecture_pipeline" / "gpu"

app = modal.App(APP_NAME)
models = modal.Volume.from_name("quri-lecture-models", create_if_missing=True)
jobs = modal.Volume.from_name("quri-lecture-jobs", create_if_missing=True)
secret = modal.Secret.from_name("quri-lecture-gpu")

web_image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("ffmpeg")
    .pip_install("fastapi[standard]", "python-multipart", "numpy")
    .run_commands(CLEAR_VOLUME_MOUNTS)
    .env({"PYTHONPATH": "/root"})
    .add_local_dir(GPU_HELPERS, remote_path="/root/quri_gpu")
)

asr_image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04", add_python="3.11")
    # Triton JIT-compiles a CUDA driver shim on first kernel launch and needs gcc.
    .apt_install("ffmpeg", "git", "build-essential")
    .pip_install(
        "transformers[torch,audio]>=5.27.0",
        "accelerate",
        "huggingface_hub",
        "numpy",
        "soundfile",
        "torch",
        "torchaudio",
        "pyannote.audio",
        "silero-vad",
        "onnxruntime",
        "fastapi[standard]",
    )
    .run_commands(CLEAR_VOLUME_MOUNTS)
    .env({"PYTHONPATH": "/root"})
    .add_local_dir(GPU_HELPERS, remote_path="/root/quri_gpu")
)

tts_image = (
    modal.Image.from_registry("nvidia/cuda:12.8.0-devel-ubuntu22.04", add_python="3.11")
    .apt_install("ffmpeg", "git", "git-lfs", "build-essential", "curl")
    .pip_install("uv", "huggingface_hub", "numpy", "fastapi[standard]")
    .run_commands(
        f"git clone --filter=blob:none https://github.com/index-tts/index-tts.git {INDEXTTS_ROOT}",
        f"cd {INDEXTTS_ROOT} && git checkout {INDEXTTS_COMMIT}",
        f"cd {INDEXTTS_ROOT} && uv sync --frozen",
        # IndexTTS no longer ships its example voices in git; fetch the stock voices
        # used for speakers without enough clean speech, at image build time (CPU).
        f"mkdir -p {INDEXTTS_ROOT}/examples && cd {INDEXTTS_ROOT}/examples && "
        "for n in 01 02 03 04 05 06 07 08 09 11 12; do "
        "curl -fsSL -o voice_$n.wav "
        "https://huggingface.co/spaces/IndexTeam/IndexTTS-2-Demo/resolve/main/examples/voice_$n.wav; done",
        CLEAR_VOLUME_MOUNTS,
    )
    # Match the huggingface-hub and numpy versions IndexTTS expects.
    .pip_install("huggingface-hub==0.35.0", "numpy==2.2.6")
    .env({"PYTHONPATH": "/root"})
    .add_local_dir(GPU_HELPERS, remote_path="/root/quri_gpu")
)


def _prepare_wav(src: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "16000", str(dest)],
        check=True,
    )
    return dest


def _prepare_model_dirs() -> None:
    # Set cache paths only after the /models Volume is mounted.
    os.environ.update(MODEL_CACHE_ENV)
    for name in ("hf", "torch", "cache", "indextts", "indextts-examples"):
        Path(MODEL_DIR, name).mkdir(parents=True, exist_ok=True)
    Path(MODEL_DIR, "hf", "hub").mkdir(parents=True, exist_ok=True)
    Path(MODEL_DIR, "hf", "transformers").mkdir(parents=True, exist_ok=True)


def _model_bytes() -> int:
    root = Path(MODEL_DIR)
    if not root.exists():
        return 0
    total = 0
    for path in root.rglob("*"):
        if path.is_file():
            try:
                total += path.stat().st_size
            except OSError:
                continue
    return total


def _commit_models_if_grown(before: int) -> None:
    if _model_bytes() > before:
        models.commit()


def _reload_jobs_safe() -> None:
    """Reload the jobs Volume without racing concurrent API requests.

    Modal raises RuntimeError when reload() runs while any file on the Volume
    is still open in this container. Treat that busy/open-files case as a
    skipped reload so download handlers can keep serving from the current mount.
    """
    with _JOBS_RELOAD_LOCK:
        try:
            jobs.reload()
        except RuntimeError as exc:
            message = str(exc).lower()
            if "open file" in message or "busy" in message:
                return
            raise


def _lines_tar_cache_path(job_id: str) -> Path:
    return LINES_TAR_DIR / f"{job_id}.tar"


def _remove_lines_tar_cache(job_id: str) -> None:
    tar_path = _lines_tar_cache_path(job_id)
    tar_path.unlink(missing_ok=True)
    tar_path.with_name(tar_path.name + ".part").unlink(missing_ok=True)


@app.cls(
    image=asr_image,
    gpu=["L4", "A10G"],
    timeout=2 * 60 * 60,
    volumes={MODEL_DIR: models, JOBS_DIR: jobs},
    secrets=[secret],
    max_containers=ASR_WORKERS,
    scaledown_window=10,
)
class AsrWorker:
    @modal.enter()
    def load(self):
        models.reload()
        _prepare_model_dirs()
        from quri_gpu.asr_engine import load_cohere, load_silero_vad

        before = _model_bytes()
        load_cohere()
        load_silero_vad()
        _commit_models_if_grown(before)

    @modal.method()
    def prepare_asr(self, job_id: str) -> dict:
        """Run VAD and pyannote diarization once on the full audio."""
        from quri_gpu.asr_engine import _read_mono, diarize_required, speech_timestamps
        from quri_gpu.jobs import job_dir

        jobs.reload()
        wav = job_dir(job_id) / "audio.wav"
        audio, sr = _read_mono(wav)
        speech = speech_timestamps(audio, sr)
        if not speech:
            speech = [{"start": 0.0, "end": audio.size / float(sr)}]
        before = _model_bytes()
        turns, diarizer = diarize_required(wav)
        _commit_models_if_grown(before)
        return {"speech": speech, "turns": turns, "diarizer": diarizer}

    @modal.method()
    def transcribe_batch(
        self, job_id: str, clips: list, model_id: str | None = None, language: str = "ja"
    ) -> list[dict]:
        """Transcribe one batch of planned Cohere clips. A failed clip fails the batch."""
        from quri_gpu.asr_engine import _read_mono, slice_audio, transcribe_clip
        from quri_gpu.jobs import job_dir

        jobs.reload()
        wav = job_dir(job_id) / "audio.wav"
        audio, sr = _read_mono(wav)
        out = []
        for clip in clips:
            piece = slice_audio(
                audio,
                sr,
                float(clip["start"]),
                float(clip["end"]),
                pad=float(clip.get("pad") or 0.0),
            )
            text, words = transcribe_clip(
                piece,
                timestamps=bool(clip.get("timestamps")),
                model_id=model_id,
                language=language,
            )
            out.append({"id": int(clip["id"]), "text": text, "words": words})
        return out


@app.cls(
    image=tts_image,
    gpu=["L4", "A10G"],
    timeout=60 * 60,
    volumes={MODEL_DIR: models, JOBS_DIR: jobs},
    secrets=[secret],
    max_containers=TTS_WORKERS,
    scaledown_window=20,
)
class TtsWorker:
    @modal.enter()
    def load(self):
        models.reload()
        _prepare_model_dirs()
        from quri_gpu.tts_engine import IndexEngine, ensure_weights

        before = _model_bytes()
        weights = Path(MODEL_DIR) / "indextts"
        cfg = ensure_weights(weights)
        import sys

        # Keep Modal's site-packages ahead of the IndexTTS venv.
        venv = Path(INDEXTTS_ROOT) / ".venv/lib/python3.11/site-packages"
        if INDEXTTS_ROOT not in sys.path:
            sys.path.append(INDEXTTS_ROOT)
        if venv.exists() and str(venv) not in sys.path:
            sys.path.append(str(venv))
        self.engine = IndexEngine(weights, cfg)
        from quri_gpu.tts_engine import prepare_stock_voices

        self.examples = prepare_stock_voices(
            Path(INDEXTTS_ROOT) / "examples", Path(MODEL_DIR) / "indextts-examples"
        )
        _commit_models_if_grown(before)

    @modal.method()
    def synthesize_chunk(
        self, job_id: str, lines: list[dict], speakers: dict, settings: dict
    ) -> list[dict]:
        from quri_gpu.jobs import job_dir
        from quri_gpu.tts_engine import decode_f32, emotion_clip, stock_voice_path, write_wav

        jobs.reload()
        work = job_dir(job_id)
        ja_path = work / "ja.wav"
        ja = decode_f32(ja_path, 16000) if ja_path.exists() else None
        out = []
        tmp = Path("/tmp") / f"quri-tts-{job_id}-{os.getpid()}.wav"
        for line in lines:
            idx = int(line["idx"])
            dest = work / "lines" / f"{idx:04d}.wav"
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() and dest.stat().st_size > 100:
                out.append({"idx": idx, "ok": True, "cached": True})
                continue
            speaker = speakers.get(line.get("speaker") or "") or {}
            if speaker.get("source") == "stock":
                ref = str(stock_voice_path(self.examples, int(speaker.get("stock_voice") or 1)))
            else:
                ref_path = work / Path(speaker.get("file") or f"ref-{line.get('speaker')}.wav").name
                if not ref_path.exists():
                    raise RuntimeError(f"missing voice reference for {line.get('speaker')}")
                ref = str(ref_path)
            emo_path = None
            if ja is not None:
                clip = emotion_clip(ja, 16000, line)
                if clip is not None:
                    emo = Path("/tmp") / f"quri-emo-{job_id}" / f"{idx:04d}.wav"
                    emo.parent.mkdir(parents=True, exist_ok=True)
                    write_wav(emo, clip, 16000)
                    emo_path = str(emo)
            audio = self.engine.generate_line(line, ref, emo_path, tmp, settings)
            write_wav(dest, audio)
            out.append({"idx": idx, "ok": True, "seconds": round(audio.size / 22050, 3)})
        jobs.commit()
        return out


@app.function(
    image=web_image,
    timeout=2 * 60 * 60,
    volumes={JOBS_DIR: jobs},
    secrets=[secret],
)
def run_asr_job(
    job_id: str, audio_path: str, model_id: str | None = None, language: str = "ja"
) -> dict:
    from quri_gpu.asr_engine import (
        assign_speakers,
        chunk_asr_jobs,
        collect_words,
        distinct_speakers,
        group_word_timestamps,
        guard_speaker_count,
        plan_vad_jobs,
        resolve_asr_model,
        resolve_language,
        results_by_id,
    )
    from quri_gpu.jobs import job_dir, set_status, write_json

    jobs.reload()
    set_status(job_id, status="running", stage="asr")
    jobs.commit()
    work = job_dir(job_id)
    work.mkdir(parents=True, exist_ok=True)
    try:
        _prepare_wav(Path(audio_path), work / "audio.wav")
        jobs.commit()
        model = resolve_asr_model(model_id)
        language = resolve_language(language)
        worker = AsrWorker()
        prepared = worker.prepare_asr.remote(job_id)
        clip_jobs = plan_vad_jobs(list(prepared.get("speech") or []))
        batches = chunk_asr_jobs(clip_jobs)
        total = len(clip_jobs)
        set_status(job_id, status="running", stage="asr", lines_done=0, lines_total=total)
        jobs.commit()
        replies: list[dict] = []
        calls = [(job_id, chunk, model, language) for chunk in batches]
        for batch in worker.transcribe_batch.starmap(calls):
            replies.extend(batch)
            set_status(job_id, status="running", stage="asr", lines_done=len(replies))
            jobs.commit()
        if len(replies) != total:
            raise RuntimeError("ASR workers returned fewer clips than planned.")
        words = collect_words(clip_jobs, results_by_id(replies))
        turns = list(prepared.get("turns") or [])
        labeled = assign_speakers(group_word_timestamps(words, language=language), turns)
        speakers = distinct_speakers(labeled)
        diarizer = str(prepared.get("diarizer") or "pyannote")
        guard_speaker_count(speakers, diarizer)
        result = {
            "model": model,
            "diarizer": diarizer,
            "language": language,
            "speakers": speakers,
            "segments": labeled,
            "turns": turns,
            "words": words,
        }
        write_json(work / "result.json", result)
        set_status(
            job_id,
            status="done",
            stage="asr",
            segments=len(labeled),
            model=model,
            diarizer=diarizer,
            lines_done=total,
            lines_total=total,
        )
        jobs.commit()
        return result
    except Exception as exc:
        set_status(job_id, status="failed", error=f"{type(exc).__name__}: {exc}"[:500])
        jobs.commit()
        raise


@app.function(
    image=web_image,
    timeout=2 * 60 * 60,
    volumes={JOBS_DIR: jobs},
    secrets=[secret],
)
def run_tts_job(job_id: str, chunks: list, speakers: dict, settings: dict) -> dict:
    from quri_gpu.jobs import set_status

    jobs.reload()
    worker = TtsWorker()
    done = 0
    total = sum(len(chunk) for chunk in chunks)
    try:
        for result in worker.synthesize_chunk.starmap(
            [(job_id, chunk, speakers, settings) for chunk in chunks]
        ):
            done += len(result)
            set_status(job_id, status="running", lines_done=done)
            jobs.commit()
        set_status(job_id, status="done", lines_done=total)
        jobs.commit()
        return {"job_id": job_id, "status": "done", "lines": total}
    except Exception as exc:
        set_status(job_id, status="failed", error=f"{type(exc).__name__}: {exc}"[:500])
        jobs.commit()
        raise


@app.function(
    image=web_image,
    timeout=60 * 60,
    volumes={JOBS_DIR: jobs},
    secrets=[secret],
)
@modal.concurrent(max_inputs=40)
@modal.asgi_app()
def api():
    from fastapi import FastAPI, Header, HTTPException, Request
    from fastapi.responses import FileResponse, JSONResponse, Response
    from quri_gpu.asr_engine import ASR_LANGUAGES, resolve_language
    from quri_gpu.auth import token_ok
    from quri_gpu.jobs import (
        CHUNK_BYTES,
        assemble_upload,
        job_dir,
        new_id,
        read_json,
        remove_tree,
        set_status,
        upload_dir,
        valid_id,
        write_json,
    )
    from quri_gpu.tts_engine import (
        DEFAULT_TTS_BATCH,
        DEFAULT_TTS_WORKERS,
        TTS_LANGUAGES,
        chunk_lines,
    )

    web = FastAPI(title="OpenQuri lecture GPU", docs_url=None, redoc_url=None)

    def require(authorization: str | None):
        if not token_ok(authorization):
            raise HTTPException(status_code=401, detail="Unauthorized")

    @web.get("/health")
    def health():
        return {
            "ok": True,
            "app": APP_NAME,
            "hf_token": bool((os.environ.get("HF_TOKEN") or "").strip()),
            "asr_languages": list(ASR_LANGUAGES),
            "tts_languages": list(TTS_LANGUAGES),
        }

    @web.post("/v1/uploads")
    async def start_upload(request: Request, authorization: str | None = Header(default=None)):
        require(authorization)
        body = await request.json()
        upload_id = new_id()
        folder = upload_dir(upload_id)
        folder.mkdir(parents=True, exist_ok=True)
        write_json(
            folder / "meta.json",
            {
                "id": upload_id,
                "filename": Path(str(body.get("filename") or "audio.bin")).name[-80:]
                or "audio.bin",
                "bytes": int(body.get("bytes") or 0),
                "complete": False,
            },
        )
        await jobs.commit.aio()
        return {"upload_id": upload_id, "chunk_bytes": CHUNK_BYTES}

    @web.put("/v1/uploads/{upload_id}/chunks/{index}")
    async def put_chunk(
        upload_id: str,
        index: int,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        require(authorization)
        if not valid_id(upload_id) or index < 0 or index > 100000:
            raise HTTPException(status_code=400, detail="Bad upload")
        folder = upload_dir(upload_id)
        if not (folder / "meta.json").exists():
            await jobs.reload.aio()
        if not (folder / "meta.json").exists():
            raise HTTPException(status_code=404, detail="Unknown upload")
        data = await request.body()
        if len(data) > CHUNK_BYTES:
            raise HTTPException(status_code=413, detail="Chunk too large")
        (folder / f"chunk-{index:05d}").write_bytes(data)
        return {"ok": True, "index": index, "bytes": len(data)}

    @web.post("/v1/uploads/{upload_id}/complete")
    async def complete_upload(upload_id: str, authorization: str | None = Header(default=None)):
        require(authorization)
        if not valid_id(upload_id):
            raise HTTPException(status_code=400, detail="Bad upload")
        await jobs.reload.aio()
        try:
            path = assemble_upload(upload_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await jobs.commit.aio()
        return {"upload_id": upload_id, "bytes": path.stat().st_size, "path": str(path)}

    @web.delete("/v1/uploads/{upload_id}")
    async def delete_upload(upload_id: str, authorization: str | None = Header(default=None)):
        require(authorization)
        if not valid_id(upload_id):
            raise HTTPException(status_code=400, detail="Bad upload")
        await jobs.reload.aio()
        remove_tree(upload_dir(upload_id))
        await jobs.commit.aio()
        return {"ok": True, "deleted": upload_id}

    @web.post("/v1/asr")
    async def start_asr(request: Request, authorization: str | None = Header(default=None)):
        require(authorization)
        body = await request.json()
        await jobs.reload.aio()
        audio = None
        if body.get("upload_id"):
            meta = read_json(upload_dir(body["upload_id"]) / "meta.json")
            audio = upload_dir(body["upload_id"]) / (meta.get("filename") or "audio.bin")
        elif body.get("audio_url"):
            raise HTTPException(
                status_code=400,
                detail="Send a completed upload_id. Direct URL fetch is not enabled.",
            )
        if audio is None or not Path(audio).exists():
            raise HTTPException(status_code=400, detail="Audio upload is missing.")
        suffix = Path(audio).suffix.lower()
        if suffix in {".mp4", ".mkv", ".mov", ".webm", ".avi"}:
            raise HTTPException(
                status_code=400, detail="Send extracted audio (m4a/wav), not the lecture video."
            )
        job_id = new_id()
        folder = job_dir(job_id)
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / Path(audio).name
        shutil.copyfile(audio, dest)
        set_status(job_id, status="queued", stage="asr", kind="asr")
        await jobs.commit.aio()
        try:
            language = resolve_language(body.get("language"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        run_asr_job.spawn(job_id, str(dest), body.get("model"), language)
        return {"job_id": job_id, "status": "queued"}

    @web.post("/v1/tts")
    async def start_tts(request: Request, authorization: str | None = Header(default=None)):
        require(authorization)
        body = await request.json()
        await jobs.reload.aio()
        spec = body.get("spec") or {}
        lines = list(spec.get("lines") or [])
        if not lines:
            raise HTTPException(status_code=400, detail="No lines to voice.")
        job_id = new_id()
        folder = job_dir(job_id)
        (folder / "lines").mkdir(parents=True, exist_ok=True)
        write_json(folder / "spec.json", spec)
        ja_upload = body.get("ja_upload_id")
        if ja_upload:
            meta = read_json(upload_dir(ja_upload) / "meta.json")
            src = upload_dir(ja_upload) / (meta.get("filename") or "audio.bin")
            _prepare_wav(src, folder / "ja.wav")
        for speaker in spec.get("speakers") or []:
            upload_id = (body.get("ref_uploads") or {}).get(speaker.get("key"))
            if speaker.get("source") == "stock" or not upload_id:
                continue
            meta = read_json(upload_dir(upload_id) / "meta.json")
            src = upload_dir(upload_id) / (meta.get("filename") or "ref.wav")
            shutil.copyfile(
                src, folder / Path(speaker.get("file") or f"ref-{speaker['key']}.wav").name
            )
        speakers = {sp["key"]: sp for sp in spec.get("speakers") or []}
        settings = dict(spec.get("settings") or {})
        lang = str(spec.get("lang") or settings.get("lang") or "en").lower()
        if lang not in TTS_LANGUAGES:
            raise HTTPException(status_code=400, detail=f"IndexTTS-2.5 cannot voice '{lang}'.")
        settings["lang"] = lang
        chunks = chunk_lines(
            lines,
            int(body.get("chunk_size") or DEFAULT_TTS_BATCH),
            int(body.get("workers") or DEFAULT_TTS_WORKERS),
        )
        set_status(
            job_id,
            status="queued",
            stage="tts",
            kind="tts",
            lines_total=len(lines),
            lines_done=0,
            chunks=len(chunks),
        )
        await jobs.commit.aio()
        run_tts_job.spawn(job_id, chunks, speakers, settings)
        return {"job_id": job_id, "status": "queued", "lines": len(lines)}

    @web.get("/v1/jobs/{job_id}")
    def job_status(job_id: str, authorization: str | None = Header(default=None)):
        require(authorization)
        if not valid_id(job_id):
            raise HTTPException(status_code=400, detail="Bad job")
        _reload_jobs_safe()
        path = job_dir(job_id) / "status.json"
        if not path.exists():
            raise HTTPException(status_code=404, detail="Unknown job")
        payload = read_json(path)
        result = job_dir(job_id) / "result.json"
        if result.exists():
            payload["result"] = read_json(result)
        return payload

    @web.get("/v1/jobs/{job_id}/lines.tar")
    def job_lines_tar(job_id: str, authorization: str | None = Header(default=None)):
        require(authorization)
        if not valid_id(job_id):
            raise HTTPException(status_code=400, detail="Bad job")
        _reload_jobs_safe()
        folder = job_dir(job_id) / "lines"
        if not folder.is_dir():
            raise HTTPException(status_code=404, detail="Lines not ready")
        takes = sorted(path for path in folder.glob("*.wav") if path.is_file())
        if not takes:
            raise HTTPException(status_code=404, detail="Lines not ready")
        import tarfile

        tar_path = _lines_tar_cache_path(job_id)
        tar_path.parent.mkdir(parents=True, exist_ok=True)
        newest = max(path.stat().st_mtime for path in takes)
        if not tar_path.exists() or tar_path.stat().st_mtime < newest:
            tmp = tar_path.with_name(tar_path.name + ".part")
            with tarfile.open(tmp, "w") as archive:
                for path in takes:
                    archive.add(path, arcname=path.name)
            tmp.replace(tar_path)
        return FileResponse(tar_path, media_type="application/x-tar", filename="lines.tar")

    @web.get("/v1/jobs/{job_id}/lines/{idx}")
    def job_line(job_id: str, idx: int, authorization: str | None = Header(default=None)):
        require(authorization)
        if not valid_id(job_id):
            raise HTTPException(status_code=400, detail="Bad job")
        path = job_dir(job_id) / "lines" / f"{int(idx):04d}.wav"
        if not path.exists():
            _reload_jobs_safe()
        if not path.exists():
            raise HTTPException(status_code=404, detail="Line not ready")
        data = path.read_bytes()
        return Response(content=data, media_type="audio/wav")

    @web.delete("/v1/jobs/{job_id}")
    async def delete_job(job_id: str, authorization: str | None = Header(default=None)):
        require(authorization)
        if not valid_id(job_id):
            raise HTTPException(status_code=400, detail="Bad job")
        await jobs.reload.aio()
        remove_tree(job_dir(job_id))
        _remove_lines_tar_cache(job_id)
        await jobs.commit.aio()
        return {"ok": True, "deleted": job_id}

    @web.exception_handler(HTTPException)
    async def http_error(_, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

    return web


@app.local_entrypoint()
def main():
    print("Deploy with: modal deploy modal_app.py")
