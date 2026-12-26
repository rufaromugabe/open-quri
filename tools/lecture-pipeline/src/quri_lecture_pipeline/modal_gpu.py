"""Production Modal GPU configuration ported from Booth PRs #68 and #69.

Key production lessons encoded here:
- Tight GPU idle scaledown windows: 10s for 6-GPU Cohere Transcribe 2.0 ASR,
  20s for 10-GPU IndexTTS-2 voicing (cuts idle GPU spend by >90%).
- Stage lines.tar in /tmp rather than inside the shared Modal /jobs Volume,
  and avoid calling Volume.reload() when a line file is already present on disk
  to prevent concurrent open-file 500 errors during parallel downloads.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModalGpuConfig:
    """Production Modal worker parameters for ASR and TTS fan-out."""

    asr_gpu: str = "L4"
    asr_max_containers: int = 6
    asr_scaledown_window_sec: int = 10
    tts_gpu: str = "L4"
    tts_max_containers: int = 10
    tts_scaledown_window_sec: int = 20
    tar_staging_dir: str = "/tmp"
    reload_volume_only_if_missing: bool = True


DEFAULT_MODAL_CONFIG = ModalGpuConfig()
