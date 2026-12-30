"""IndexTTS-2.5 helpers used by the Modal GPU workers."""

from __future__ import annotations

import io
import re
import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 22050
EMO_SR = 16000
INDEXTTS_COMMIT = "d9e41aac89fd00b3d71497fddb287b7f24613712"
WEIGHTS_REPO = "IndexTeam/IndexTTS-2.5"
WEIGHTS_REV = "c39ce5ba981572cb187443877ff559dfb246ce63"
TTS_LANGUAGES = ("zh", "en", "ja", "es", "ar")
DEFAULT_GEN = {
    "do_sample": True,
    "temperature": 0.8,
    "top_p": 0.8,
    "top_k": 30,
    "num_beams": 3,
    "repetition_penalty": 10.0,
    "length_penalty": 0.0,
    "max_mel_tokens": 1500,
}


def wav_bytes(x: np.ndarray, sr: int = SR) -> bytes:
    pcm = (np.clip(x, -1.0, 1.0) * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(pcm.tobytes())
    return buf.getvalue()


def write_wav(path: Path, x: np.ndarray, sr: int = SR) -> None:
    path.write_bytes(wav_bytes(x, sr))


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        sr, n, ch = handle.getframerate(), handle.getnframes(), handle.getnchannels()
        raw = handle.readframes(n)
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x, sr


def decode_f32(path: Path, sr: int) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def trim_silence(x: np.ndarray, sr: int = SR, db: float = -45.0, pad: float = 0.05) -> np.ndarray:
    if x.size == 0:
        return x
    thr = 10 ** (db / 20.0)
    idx = np.flatnonzero(np.abs(x) > thr)
    if idx.size == 0:
        return x
    a = max(0, int(idx[0] - pad * sr))
    b = min(x.size, int(idx[-1] + pad * sr))
    return x[a:b]


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?;:])\s+", text.strip())
    out, cur = [], ""
    for part in parts:
        if cur and len(cur) + len(part) < 90:
            cur = (cur + " " + part).strip()
        else:
            if cur:
                out.append(cur)
            cur = part
    if cur:
        out.append(cur)
    return out or [text]


def emotion_clip(ja: np.ndarray, sr: int, line: dict) -> np.ndarray | None:
    total = ja.size / sr
    start = max(0.0, float(line["start"]) - 0.15)
    end = min(total, float(line["end"]) + 0.15)
    if end - start < 0.8:
        mid = (float(line["start"]) + float(line["end"])) / 2
        start = max(0.0, mid - 1.25)
        end = min(total, mid + 1.25)
    clip = ja[int(start * sr) : int(end * sr)]
    if clip.size < int(0.3 * sr):
        return None
    max_len = int(12.0 * sr)
    if clip.size > max_len:
        clip = clip[:max_len]
    return clip


DEFAULT_TTS_BATCH = 16
DEFAULT_TTS_WORKERS = 10


def chunk_lines(
    lines: list[dict],
    size: int = DEFAULT_TTS_BATCH,
    workers: int = DEFAULT_TTS_WORKERS,
) -> list[list[dict]]:
    """Split TTS lines into ordered GPU batches of about `size` segments.

    Batches stay near 10–20 lines when possible and are balanced across at most
    `workers` parallel Modal containers so leftover tails are not one tiny call.
    """
    n = len(lines)
    if n == 0:
        return []
    size = max(1, int(size))
    workers = max(1, int(workers))
    n_chunks = min(workers, max(1, (n + size - 1) // size))
    base, extra = divmod(n, n_chunks)
    chunks: list[list[dict]] = []
    index = 0
    for i in range(n_chunks):
        take = base + (1 if i < extra else 0)
        chunks.append(lines[index : index + take])
        index += take
    return chunks


class IndexEngine:
    def __init__(self, model_dir: Path, cfg_path: Path):
        import torch
        from indextts.infer_v2_5 import IndexTTS2

        self.torch = torch
        major, _ = torch.cuda.get_device_capability(0) if torch.cuda.is_available() else (0, 0)
        self.tts = IndexTTS2(
            cfg_path=str(cfg_path),
            model_dir=str(model_dir),
            use_bf16=major >= 8,
            device="cuda:0" if torch.cuda.is_available() else "cpu",
            use_cuda_kernel=False,
            use_deepspeed=False,
            use_torch_compile=False,
            use_qwen_emo=False,
        )

    def infer_once(
        self,
        text: str,
        factor: float,
        path: Path,
        ref: str,
        emo_path: str | None,
        seed: int,
        settings: dict,
    ) -> np.ndarray:
        self.torch.manual_seed(seed)
        self.tts.infer(
            spk_audio_prompt=ref,
            text=text,
            output_path=str(path),
            lang=str(settings.get("lang") or "en"),
            emo_audio_prompt=emo_path,
            emo_alpha=(settings.get("emo_alpha", 0.7) if emo_path else 1.0),
            duration_factor=float(factor),
            max_text_tokens_per_segment=120,
            verbose=False,
            text_normalization=True,
            **(settings.get("gen") or DEFAULT_GEN),
        )
        audio, sr = read_wav(path)
        if sr != SR:
            raise RuntimeError(f"unexpected sample rate {sr}")
        return trim_silence(audio)

    def generate_line(
        self, line: dict, ref: str, emo_path: str | None, tmp: Path, settings: dict
    ) -> np.ndarray:
        slot = float(line.get("slot") or max(0.2, float(line["end"]) - float(line["start"])))
        max_slot = float(line.get("max_slot") or slot)
        min_factor = float(settings.get("min_factor") or 0.8)
        target = max_slot * float(settings.get("fit_margin") or 0.97)
        factor = 1.0
        candidates = []
        for attempt in range(1 + int(settings.get("max_refine") or 2)):
            audio = self.infer_once(
                line["text"],
                factor,
                tmp,
                ref,
                emo_path,
                int(settings.get("seed") or 1234) + attempt,
                settings,
            )
            length = audio.size / SR
            candidates.append((audio, length, factor))
            if length <= max_slot or factor <= min_factor + 1e-6:
                break
            factor = max(min_factor, factor * target / max(length, 1e-3))
        fits = [c for c in candidates if c[1] <= max_slot]
        chosen = (
            min(fits, key=lambda c: abs(c[1] - slot))
            if fits
            else min(candidates, key=lambda c: c[1])
        )
        return chosen[0]


def ensure_weights(model_dir: Path) -> Path:
    cfg = model_dir / "config.yaml"
    if cfg.exists():
        return cfg
    from huggingface_hub import snapshot_download

    model_dir.mkdir(parents=True, exist_ok=True)
    snapshot_download(WEIGHTS_REPO, revision=WEIGHTS_REV, local_dir=str(model_dir))
    if not cfg.exists():
        raise RuntimeError("IndexTTS weights downloaded but config.yaml is missing.")
    return cfg


STOCK_VOICE_NUMBERS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12)
STOCK_VOICE_URL = "https://huggingface.co/spaces/IndexTeam/IndexTTS-2-Demo/resolve/main/examples"


def _has_stock_voices(folder: Path) -> bool:
    return (folder / "voice_01.wav").is_file()


def prepare_stock_voices(image_examples: Path, cached: Path) -> Path:
    """Folder holding the stock voices (voice_01.wav ...).

    IndexTTS no longer ships example voices in git, so the image folder can be
    empty and an earlier run may have cached that empty folder on the Volume.
    Prefer whichever folder has the voices, copy them onto the Volume, and only
    download them if neither has them.
    """
    import shutil

    if _has_stock_voices(cached):
        return cached
    cached.mkdir(parents=True, exist_ok=True)
    if _has_stock_voices(image_examples):
        for wav in sorted(image_examples.glob("voice_*.wav")):
            shutil.copy2(wav, cached / wav.name)
        return cached
    import urllib.request

    for number in STOCK_VOICE_NUMBERS:
        name = f"voice_{number:02d}.wav"
        urllib.request.urlretrieve(f"{STOCK_VOICE_URL}/{name}", cached / name)
    if not _has_stock_voices(cached):
        raise RuntimeError("Stock voices could not be prepared.")
    return cached


def stock_voice_path(examples: Path, stock: int) -> Path:
    names = [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12]
    number = names[(max(1, int(stock)) - 1) % len(names)]
    path = examples / f"voice_{number:02d}.wav"
    if path.exists():
        return path
    raise RuntimeError(f"Stock voice {stock} is missing.")
