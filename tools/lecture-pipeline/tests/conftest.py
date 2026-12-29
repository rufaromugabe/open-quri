"""Keep tests offline: no real credentials or Modal login leak into them."""

from __future__ import annotations

import pytest

_VARS = (
    "GEMINI_API_KEY",
    "VERTEX_SA_JSON",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GOOGLE_CLOUD_PROJECT",
    "QURI_TRANSLATE_BACKEND",
    "QURI_GEMINI_MODEL",
    "QURI_VERTEX_MODEL",
    "QURI_VERTEX_LOCATION",
    "QURI_TRANSLATE_BATCH",
    "QURI_GPU_ENDPOINT",
    "QURI_GPU_TOKEN",
    "QURI_GPU_APP",
    "QURI_DUB_CACHE",
    "HF_TOKEN",
    "MODAL_TOKEN_ID",
    "MODAL_TOKEN_SECRET",
)


@pytest.fixture(autouse=True)
def _offline_env(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory):
    for name in _VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MODAL_CONFIG_PATH", str(tmp_path_factory.getbasetemp() / "no-modal.toml"))
