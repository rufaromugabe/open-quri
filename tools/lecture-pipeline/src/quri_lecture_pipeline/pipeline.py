"""End-to-end lecture dubbing: ASR, diarization, slide sync, translation, voice, export."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

from py_models import LectureRecording

from .cache import cache_dir_for, digest_of, file_digest, read_json, write_json
from .english_keep import (
    describe_stretches,
    english_caption,
    find_kept_lines,
    restore_spacing,
)
from .export import build_recording_bundle
from .gpu.asr_engine import resolve_language
from .gpu_client import GpuClient, GpuError, assert_sane_asr_result
from .layout import detect_layout
from .media import extract_wav, probe_duration, write_m4a
from .segment import cues_from_asr
from .slide_sync import SlideSyncError, build_slide_timeline, slide_sync_available, slide_texts
from .slides import SlideSegment, map_lines_to_slides
from .sound_restore import detect_for_pipeline
from .translate import TranslationConfig, translate_cues
from .voice import can_voice, dub_locale, select_references
from .vtt import parse_vtt, split_long_cues


@dataclass
class DubJob:
    out: Path
    video: Path
    source_locale: str
    targets: list[str]
    dub_locales: list[str] | None = None
    vtt: Path | None = None
    timeline: list[SlideSegment] = field(default_factory=list)
    slide_pdf: Path | None = None
    slide_pdf_locale: str | None = None
    slide_material_id: str | None = None
    slide_documents: dict[str, str] = field(default_factory=dict)
    max_window_sec: float = 15.0


def plan_voice_locales(
    targets: list[str], source_locale: str, requested: list[str] | None
) -> tuple[list[str], list[str]]:
    """Return (locales to voice, requested locales IndexTTS cannot voice)."""
    wanted = targets if requested is None else requested
    wanted = [c for c in dict.fromkeys(wanted) if c != source_locale and c in targets]
    return [c for c in wanted if can_voice(c)], [c for c in wanted if not can_voice(c)]


def _warn(message: str) -> None:
    print(f"[WARN] {message}", file=sys.stderr)


def transcribe_cached(gpu: GpuClient, audio: Path, language: str, work: Path) -> dict:
    result_file = work / f"asr-{language}.json"
    pending_file = work / f"asr-{language}.pending.json"
    cached = read_json(result_file)
    if isinstance(cached, dict):
        assert_sane_asr_result(cached)
        print(f"Reusing cached ASR transcript ({len(cached['segments'])} segments).")
        return cached

    def remember(state: dict | None) -> None:
        if state is None:
            pending_file.unlink(missing_ok=True)
        else:
            write_json(pending_file, state)

    print("Transcribing and diarizing on the GPU app ...")
    return gpu.transcribe(
        audio,
        language,
        pending=read_json(pending_file),
        remember=remember,
        store=lambda result: write_json(result_file, result),
    )


def _layout(video: Path, pdf: Path | None, timeline: list[SlideSegment], duration: float):
    try:
        region, speaker = detect_layout(video, pdf, timeline, duration)
    except Exception as exc:  # layout hints are optional
        _warn(f"slide/speaker layout detection failed: {exc}")
        return None, None
    if speaker and "position" not in speaker:
        cx = speaker["x"] + speaker["width"] / 2
        cy = speaker["y"] + speaker["height"] / 2
        speaker = {
            **speaker,
            "position": ("bottom-" if cy >= 0.5 else "top-") + ("left" if cx < 0.5 else "right"),
        }
    return region, speaker


def sync_slides(job: DubJob, duration: float, work: Path):
    """Return (timeline, slideRegion, speakerBox), cached per PDF."""
    pdf = job.slide_pdf if job.slide_pdf and job.slide_pdf.is_file() else None
    key = digest_of(
        [
            file_digest(pdf) if pdf else None,
            job.slide_pdf_locale,
            [s.__dict__ for s in job.timeline],
        ]
    )
    cache = work / f"slides-{key}.json"
    cached = read_json(cache)
    if isinstance(cached, dict):
        return [SlideSegment(**s) for s in cached["timeline"]], cached["region"], cached["speaker"]

    timeline = list(job.timeline)
    same_language = (job.slide_pdf_locale or job.source_locale) == job.source_locale
    built = False
    if not timeline and pdf is not None:
        if slide_sync_available():
            print("Matching video frames to slide pages ...")
            try:
                timeline = build_slide_timeline(
                    job.video, pdf, duration=duration, same_language=same_language
                )
                built = True
            except SlideSyncError as exc:
                _warn(f"slide sync failed: {exc}")
        else:
            _warn("slide sync needs ffmpeg, ffprobe and pdftoppm.")
    region, speaker = _layout(job.video, pdf, timeline, duration)
    covered = sum(s.end - s.start for s in timeline)
    if built and pdf is not None and region and covered < 0.5 * duration:
        retry = build_slide_timeline(
            job.video, pdf, duration=duration, same_language=same_language, slide_region=region
        )
        if sum(s.end - s.start for s in retry) > covered:
            timeline = retry
            region, speaker = _layout(job.video, pdf, timeline, duration)
    if built:
        if timeline:
            pages = len({s.page for s in timeline})
            print(f"Slide sync: {len(timeline)} segments across {pages} pages.")
        else:
            _warn("no slide page matched the video; exporting without a slide timeline.")
    write_json(
        cache,
        {"timeline": [s.__dict__ for s in timeline], "region": region, "speaker": speaker},
    )
    return timeline, region, speaker


def run_dub(job: DubJob, *, gpu: GpuClient | None = None) -> LectureRecording:
    language = None if job.vtt else resolve_language(job.source_locale)
    voiced, unsupported = plan_voice_locales(job.targets, job.source_locale, job.dub_locales)
    if unsupported:
        _warn(
            f"IndexTTS-2.5 cannot voice {', '.join(unsupported)}; "
            "those locales get translated transcripts only."
        )
    work = cache_dir_for(job.out) / file_digest(job.video)[:16]
    work.mkdir(parents=True, exist_ok=True)
    duration = probe_duration(job.video)
    source_wav = work / "source.wav"
    if not source_wav.is_file():
        extract_wav(job.video, source_wav)
    source_m4a = work / "source.m4a"
    if not source_m4a.is_file():
        write_m4a(source_wav, source_m4a)

    owns = gpu is None and (language is not None or voiced)
    client = GpuClient() if owns else gpu
    try:
        turns: list[dict] | None = None
        if job.vtt:
            cues = split_long_cues(
                parse_vtt(job.vtt.read_text(encoding="utf-8")), max_window_sec=job.max_window_sec
            )
        else:
            assert client is not None and language is not None
            result = transcribe_cached(client, source_m4a, language, work)
            turns = result.get("turns")
            cues = cues_from_asr(result, max_window_sec=job.max_window_sec)
        if not cues:
            raise GpuError("The transcript is empty.")
        kept, kept_stretches = find_kept_lines(cues, job.source_locale)
        print(describe_stretches(kept_stretches))
        restored: dict[int, str] = {}
        for i, flag in enumerate(kept):
            if flag:
                restored[i] = restore_spacing(cues[i].text)
                cues[i].text = restored[i] or cues[i].text

        timeline, region, speaker = sync_slides(job, duration, work)
        pages = map_lines_to_slides(cues, timeline)
        texts = slide_texts(job.slide_pdf) if job.slide_pdf and job.slide_pdf.is_file() else {}
        cfg = TranslationConfig(
            provider_mode="gemini", source_locale=job.source_locale, cache_dir=work / "translate"
        )
        translations: dict[str, list[str]] = {}
        for target in job.targets:
            if target != job.source_locale:
                translations[target] = translate_cues(
                    cues, target_locale=target, config=cfg, slide_pages=pages, slide_texts=texts
                )

        # English captions of kept lines say what was spoken, not a paraphrase.
        if "en" in translations:
            for i in restored:
                translations["en"][i] = english_caption(cues[i].text)

        media_urls = {job.source_locale: job.video.name}
        if voiced:
            assert client is not None
            health = client.health()
            supported = health.get("tts_languages") or ["en"]
            blocked = [c for c in voiced if c not in supported]
            if blocked:
                raise GpuError(
                    f"This GPU endpoint cannot voice {', '.join(blocked)}. Deploy "
                    "tools/lecture-pipeline/modal_app.py or limit --dub-lang."
                )
            ref_dir = work / "voice-refs"
            speakers = select_references(cues, turns, source_wav, ref_dir)
            # Music, demo sounds and applause where nobody speaks, found once for all dubs.
            sounds = detect_for_pipeline(source_wav)
            for locale in voiced:
                dest = dub_locale(
                    client,
                    locale=locale,
                    cues=cues,
                    texts=translations[locale],
                    speakers=speakers,
                    ref_dir=ref_dir,
                    video=job.video,
                    source_wav=source_wav,
                    source_m4a=source_m4a,
                    duration=duration,
                    work=work,
                    dest=job.out / f"dubbed-{locale}.mp4",
                    kept=kept,
                    kept_stretches=kept_stretches,
                    sounds=sounds,
                )
                if dest.is_file() and dest.stat().st_size > 0:
                    media_urls[locale] = dest.name
    finally:
        if owns and client is not None:
            client.close()

    bundle = build_recording_bundle(
        source_locale=job.source_locale,
        cues=cues,
        translations=translations,
        slide_timeline=timeline,
        media_urls=media_urls,
        slide_material_id=job.slide_material_id,
        slide_documents=job.slide_documents,
        duration=duration,
        slide_region=region,
        speaker_box=speaker,
    )
    # The contract has no field for this, so the kept lines travel beside the bundle and
    # are written into recording.json after export.
    object.__setattr__(bundle, "_kept_english", [i for i, flag in enumerate(kept) if flag])
    return bundle
