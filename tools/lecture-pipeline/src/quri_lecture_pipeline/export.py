"""Export locale-agnostic OpenQuri recording.json bundles validated by quri-contracts."""

from __future__ import annotations

import json
from pathlib import Path

from py_models import (
    LectureRecording,
    RecordingMediaTrack,
    RecordingRegion,
    RecordingSlides,
    RecordingSlideSegment,
    RecordingSpeakerBox,
    RecordingTranscriptLine,
)

from .slides import SlideSegment, map_lines_to_slides
from .vtt import TimedCue


def _fill_pages(cues: list[TimedCue], timeline: list[SlideSegment]) -> list[int]:
    """Slide page per cue. Lines in a gap keep the previous page (the contract needs >= 1)."""
    pages = map_lines_to_slides(cues, timeline)
    last = timeline[0].page if timeline else 1
    filled: list[int] = []
    for page in pages:
        if page is not None:
            last = page
        filled.append(last)
    return filled


def build_recording_bundle(
    *,
    source_locale: str,
    cues: list[TimedCue],
    translations: dict[str, list[str]],
    slide_timeline: list[SlideSegment],
    media_urls: dict[str, str],
    slide_material_id: str | None = None,
    slide_documents: dict[str, str] | None = None,
    duration: float | None = None,
    slide_region: dict[str, float] | None = None,
    speaker_box: dict[str, float] | None = None,
) -> LectureRecording:
    """Build and validate a locale-agnostic LectureRecording contract object."""
    available_locales = [source_locale] + [code for code in translations if code != source_locale]
    computed_duration = (
        duration if duration is not None else (max((c.end for c in cues), default=0.0))
    )
    slide_pages = _fill_pages(cues, slide_timeline)

    lines: list[RecordingTranscriptLine] = []
    for idx, cue in enumerate(cues):
        text_map: dict[str, str] = {source_locale: cue.text}
        mt_locales: list[str] = []
        for locale, translated_list in translations.items():
            if locale == source_locale:
                continue
            if idx < len(translated_list):
                text_map[locale] = translated_list[idx]
                mt_locales.append(locale)
        lines.append(
            RecordingTranscriptLine(
                idx=idx,
                start=cue.start,
                end=cue.end,
                speaker=cue.speaker,
                text=text_map,
                slidePage=slide_pages[idx],
                machineTranslatedLocales=mt_locales,
            )
        )

    # Only tracks that exist are listed; the player falls back for transcript-only locales.
    media: dict[str, RecordingMediaTrack] = {}
    for locale in available_locales:
        url = media_urls.get(locale)
        if not url:
            if locale != source_locale:
                continue
            url = f"original-{source_locale}.mp4"
        media[locale] = RecordingMediaTrack(
            videoUrl=url,
            machineTranslated=(locale != source_locale),
        )

    slides = RecordingSlides(
        materialId=slide_material_id or "",
        documents=slide_documents or {},
    )

    return LectureRecording(
        sourceLocale=source_locale,
        availableLocales=available_locales,
        duration=round(computed_duration, 3),
        media=media,
        slides=slides,
        lines=lines,
        slideTimeline=[
            RecordingSlideSegment(start=seg.start, end=seg.end, page=seg.page)
            for seg in slide_timeline
        ],
        slideRegion=RecordingRegion(**slide_region) if slide_region else None,
        speakerBox=RecordingSpeakerBox(**speaker_box) if speaker_box else None,
    )


def export_recording_bundle(recording: LectureRecording, output_dir: Path) -> Path:
    """Write recording.json into output_dir and return the written path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "recording.json"
    target.write_text(
        json.dumps(recording.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target
