"""Unit tests for the locale-agnostic lecture pipeline."""

from __future__ import annotations

import json
from pathlib import Path

from py_models import LectureRecording

from quri_lecture_pipeline.cli import main
from quri_lecture_pipeline.export import build_recording_bundle, export_recording_bundle
from quri_lecture_pipeline.modal_gpu import DEFAULT_MODAL_CONFIG
from quri_lecture_pipeline.slides import SlideSegment, map_lines_to_slides
from quri_lecture_pipeline.speech import clean_spoken_text
from quri_lecture_pipeline.translate import TranslationConfig, translate_cues
from quri_lecture_pipeline.vtt import parse_vtt, split_long_cues

SAMPLE_VTT = """WEBVTT

1
00:00:00.000 --> 00:00:10.000
Dr. Sato: 今日は検索拡張生成の基礎を学びます。

2
00:00:10.000 --> 00:00:46.000
Dr. Sato: 長い発話は自動的に15秒以内のセグメントに分割されます。そうすることで字幕と吹替音声とスライドの切り替えが自然に揃います。特に多言語学習では短い区切りが重要です。
"""


def test_parse_vtt_and_split_long_cues_under_15s() -> None:
    cues = parse_vtt(SAMPLE_VTT)
    assert len(cues) == 2
    assert cues[0].speaker == "Dr. Sato"

    split = split_long_cues(cues, max_window_sec=15.0)
    assert len(split) >= 4
    assert all(c.duration <= 15.01 for c in split)
    assert split[0].start == 0.0
    assert split[-1].end == 46.0


def test_clean_spoken_text_removes_snake_case_and_markdown() -> None:
    raw = "Use **vector_search** with `chunk_size` set to 512."
    assert clean_spoken_text(raw) == "Use vector search with chunk size set to 512."


def test_map_lines_to_slides_and_export_all_6_locales(tmp_path: Path) -> None:
    cues = split_long_cues(parse_vtt(SAMPLE_VTT), max_window_sec=15.0)
    timeline = [
        SlideSegment(start=0.0, end=20.0, page=1),
        SlideSegment(start=20.0, end=46.0, page=2),
    ]
    pages = map_lines_to_slides(cues, timeline)
    assert pages[0] == 1
    assert pages[-1] == 2

    cfg = TranslationConfig(provider_mode="mock", source_locale="ja")
    targets = ["en", "es", "fr", "ar", "hi"]
    translations = {code: translate_cues(cues, target_locale=code, config=cfg) for code in targets}
    media_urls = {"ja": "original-ja.mp4", **{code: f"dubbed-{code}.mp4" for code in targets}}

    bundle = build_recording_bundle(
        source_locale="ja",
        cues=cues,
        translations=translations,
        slide_timeline=timeline,
        media_urls=media_urls,
        slide_material_id="mat-1",
        slide_documents={"ja": "doc-ja", "en": "doc-en"},
    )
    out = export_recording_bundle(bundle, tmp_path / "out")
    loaded = LectureRecording.model_validate(json.loads(out.read_text(encoding="utf-8")))
    assert loaded.sourceLocale == "ja"
    assert loaded.availableLocales == ["ja", "en", "es", "fr", "ar", "hi"]
    assert all(len(line.text) == 6 for line in loaded.lines)


def test_cli_end_to_end_multi_locale_mock(tmp_path: Path) -> None:
    vtt_file = tmp_path / "lecture.vtt"
    vtt_file.write_text(SAMPLE_VTT, encoding="utf-8")
    slides_file = tmp_path / "slides.json"
    slides_file.write_text(
        json.dumps({"segments": [{"start": 0.0, "end": 46.0, "page": 1}]}),
        encoding="utf-8",
    )
    out_dir = tmp_path / "bundle"
    rc = main(
        [
            "--vtt",
            str(vtt_file),
            "--slides-json",
            str(slides_file),
            "--source-lang",
            "ja",
            "--target-lang",
            "en,es,fr,ar,hi",
            "--provider-mode",
            "mock",
            "--out",
            str(out_dir),
        ]
    )
    assert rc == 0
    payload = json.loads((out_dir / "recording.json").read_text(encoding="utf-8"))
    assert payload["availableLocales"] == ["ja", "en", "es", "fr", "ar", "hi"]
    assert DEFAULT_MODAL_CONFIG.asr_scaledown_window_sec == 10
    assert DEFAULT_MODAL_CONFIG.tts_scaledown_window_sec == 20
