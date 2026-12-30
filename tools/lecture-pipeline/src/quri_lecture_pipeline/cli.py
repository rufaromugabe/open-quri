"""CLI entry point for building OpenQuri multilingual lecture recording bundles."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from .english_keep import mark_kept_lines
from .export import build_recording_bundle, export_recording_bundle
from .layout import detect_layout
from .quri_source import (
    SYNTHETIC_VTT,
    QuriClient,
    QuriSourceError,
    discover_lecture_sources,
    fetch_zoom_recording,
    find_fixture_vtt,
)
from .slides import SlideSegment, load_slide_timeline
from .translate import TranslationConfig, translate_cues
from .video_source import (
    classify_video_url,
    download_file_url,
    download_video_url,
    is_http_url,
    redact_video_url,
)
from .vtt import TimedCue, parse_vtt, split_long_cues


def _video_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--video",
        default=None,
        help=(
            "Lecture video: a local file, or an http(s) URL (YouTube, Vimeo, Zoom, direct "
            ".mp4/.webm/.mov, or any yt-dlp-supported site)"
        ),
    )
    parser.add_argument(
        "--video-url",
        default=None,
        help="Lecture video URL (same as passing the URL to --video)",
    )
    parser.add_argument(
        "--slides-pdf",
        default=None,
        help="Slide PDF: a local file or an http(s) URL; copied into the bundle",
    )
    parser.add_argument(
        "--slides-locale",
        default=None,
        help="Language of --slides-pdf (default: the source locale)",
    )


def resolve_video_input(video: str | None, video_url: str | None) -> str | None:
    """Combine --video and --video-url; they must agree when both are given."""
    if video and video_url and video != video_url:
        raise QuriSourceError("Pass the video either with --video or with --video-url, not both.")
    return video_url or video


def _place_video(
    video: str, out: Path, source_locale: str, password: str | None
) -> tuple[Path, str | None]:
    """Download a video URL or copy a local video into the bundle. Returns (path, provider)."""
    stem = f"original-{source_locale}"
    if is_http_url(video):
        provider = classify_video_url(video)
        saved = download_video_url(video, out, password=password, stem=stem)
        print(f"Downloaded {provider} video -> {saved}")
        return saved, provider
    src = Path(video)
    if not src.is_file():
        raise QuriSourceError(f"Video file not found: {video}")
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{stem}{src.suffix.lower() or '.mp4'}"
    if src.resolve() != target.resolve():
        shutil.copyfile(src, target)
    print(f"Copied local video -> {target}")
    return target, "local"


def _place_slides_pdf(slides_pdf: str, out: Path, source_locale: str) -> Path:
    target = out / f"slides-{source_locale}.pdf"
    out.mkdir(parents=True, exist_ok=True)
    if is_http_url(slides_pdf):
        download_file_url(slides_pdf, target)
    else:
        src = Path(slides_pdf)
        if not src.is_file():
            raise QuriSourceError(f"Slides PDF not found: {slides_pdf}")
        if src.resolve() != target.resolve():
            shutil.copyfile(src, target)
    if not target.read_bytes().startswith(b"%PDF"):
        print(f"Warning: {target} does not look like a PDF.", file=sys.stderr)
    print(f"Saved slides PDF -> {target}")
    return target


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quri-lecture-pipeline",
        description="Build a locale-agnostic OpenQuri recording.json bundle from VTT and slides.",
    )
    parser.add_argument("--vtt", type=Path, required=True, help="Source WebVTT transcript path")
    parser.add_argument("--out", type=Path, required=True, help="Output bundle directory")
    parser.add_argument("--source-lang", default="ja", help="Source audio locale (default: ja)")
    parser.add_argument(
        "--target-lang",
        default="en",
        help="Comma-separated target locales (e.g. en,es,fr,ar,hi)",
    )
    parser.add_argument("--slides-json", type=Path, default=None, help="Optional slides.json path")
    _video_flags(parser)
    parser.add_argument(
        "--video-password",
        default=None,
        help="Password for a protected video URL (Zoom passcode etc.; default: ZOOM_PASSCODE)",
    )
    parser.add_argument(
        "--provider-mode",
        default="mock",
        choices=["mock", "gemini"],
        help="Translation provider mode (default: mock)",
    )
    parser.add_argument(
        "--max-window-sec",
        type=float,
        default=15.0,
        help="Maximum cue window length in seconds (default: 15.0)",
    )
    return parser


def build_ingest_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quri-lecture-pipeline ingest-quri",
        description=(
            "Auto-discover a lecture's video link (Zoom, YouTube, Vimeo, direct file) and slide PDFs from the OpenQuri "
            "student API (demo-api or live Quri), then build recording.json."
        ),
    )
    parser.add_argument("--quri-api-base", required=True, help="e.g. http://127.0.0.1:8001")
    parser.add_argument("--course", required=True, help="Course slug")
    parser.add_argument("--lecture", required=True, help="Lecture slug")
    parser.add_argument("--out", type=Path, required=True, help="Output bundle directory")
    parser.add_argument("--quri-token", default=None, help="Bearer token (default: QURI_API_TOKEN)")
    parser.add_argument("--quri-cookie", default=None, help="Session cookie header for live Quri")
    parser.add_argument("--source-locale", default="ja", help="Primary source locale (default: ja)")
    parser.add_argument(
        "--target-lang",
        default="en,es,fr,ar,hi",
        help="Comma-separated target locales (default: en,es,fr,ar,hi)",
    )
    parser.add_argument(
        "--zoom-passcode", default=None, help="Zoom passcode (default: ZOOM_PASSCODE)"
    )
    parser.add_argument(
        "--vtt",
        type=Path,
        default=None,
        help="Opt in to this transcript instead of running GPU ASR and diarization",
    )
    parser.add_argument(
        "--dub-lang",
        default=None,
        help="Comma-separated targets to voice (default: every target IndexTTS can voice; "
        "'none' for transcripts only)",
    )
    parser.add_argument("--slides-json", type=Path, default=None, help="Optional slides.json path")
    _video_flags(parser)
    parser.add_argument(
        "--fixture-dir",
        type=Path,
        default=None,
        help="Local fixtures (*.vtt, slides.json) used in mock mode instead of Zoom",
    )
    parser.add_argument(
        "--provider-mode",
        default=None,
        choices=["mock", "gemini"],
        help="Provider mode (default: PROVIDER_MODE env or mock)",
    )
    parser.add_argument("--max-window-sec", type=float, default=15.0)
    parser.add_argument(
        "--discover-only",
        action="store_true",
        help="Only print the discovered sources as JSON (video link passcode redacted) and exit",
    )
    parser.add_argument(
        "--download-video",
        action="store_true",
        help="Also download the discovered/given video into the bundle in mock mode",
    )
    return parser


def _detect_bundle_layout(bundle, out: Path, source_locale: str, timeline: list[SlideSegment]):
    """Detect slideRegion/speakerBox from the bundle's source video and slide PDF, when present."""
    video = next(
        (
            p
            for p in sorted(out.glob(f"original-{source_locale}.*"))
            if p.suffix.lower() in {".mp4", ".webm", ".mov", ".mkv", ".m4v"}
        ),
        None,
    )
    pdf = out / f"slides-{source_locale}.pdf"
    if not pdf.is_file():
        pdf = next(iter(sorted(out.glob("slides-*.pdf"))), pdf)
    if video is None:
        return bundle
    try:
        slide_region, speaker_box = detect_layout(
            video, pdf if pdf.is_file() else None, timeline, bundle.duration
        )
    except Exception as exc:  # detection is best-effort and must not break export
        print(f"Warning: slide/speaker layout detection failed: {exc}", file=sys.stderr)
        return bundle
    update = {}
    if slide_region:
        from py_models import RecordingRegion

        update["slideRegion"] = RecordingRegion(**slide_region)
    if speaker_box:
        from py_models import RecordingSpeakerBox

        box = dict(speaker_box)
        if "position" not in box:
            cx = box["x"] + box["width"] / 2
            cy = box["y"] + box["height"] / 2
            box["position"] = ("bottom-" if cy >= 0.5 else "top-") + (
                "left" if cx < 0.5 else "right"
            )
        update["speakerBox"] = RecordingSpeakerBox(**box)
    if slide_region or speaker_box:
        print(f"Detected layout: slideRegion={slide_region} speakerBox={speaker_box}")
    return bundle.model_copy(update=update) if update else bundle


def _build_bundle(
    *,
    raw_vtt: str,
    source_locale: str,
    targets: list[str],
    provider_mode: str,
    max_window_sec: float,
    timeline: list[SlideSegment],
    slide_material_id: str | None = None,
    slide_documents: dict[str, str] | None = None,
):
    cues: list[TimedCue] = split_long_cues(parse_vtt(raw_vtt), max_window_sec=max_window_sec)
    cfg = TranslationConfig(provider_mode=provider_mode, source_locale=source_locale)
    translations: dict[str, list[str]] = {}
    media_urls: dict[str, str] = {source_locale: f"original-{source_locale}.mp4"}
    for target in targets:
        if target == source_locale:
            continue
        translations[target] = translate_cues(cues, target_locale=target, config=cfg)
    return build_recording_bundle(
        source_locale=source_locale,
        cues=cues,
        translations=translations,
        slide_timeline=timeline,
        media_urls=media_urls,
        slide_material_id=slide_material_id,
        slide_documents=slide_documents,
    )


def _bundle_video(out: Path, source_locale: str) -> Path | None:
    return next(
        (
            p
            for p in sorted(out.glob(f"original-{source_locale}.*"))
            if p.suffix.lower() in {".mp4", ".webm", ".mov", ".mkv", ".m4v"}
        ),
        None,
    )


def _sync_local_slides(out: Path, source_locale: str, slide_locale: str) -> list[SlideSegment]:
    from .media import MediaError, probe_duration
    from .slide_sync import SlideSyncError, build_slide_timeline, slide_sync_available

    video = _bundle_video(out, source_locale)
    pdf = out / f"slides-{slide_locale}.pdf"
    if video is None or not pdf.is_file() or not slide_sync_available():
        return []
    try:
        return build_slide_timeline(
            video,
            pdf,
            duration=probe_duration(video),
            same_language=slide_locale == source_locale,
        )
    except (MediaError, SlideSyncError) as exc:
        print(f"Warning: slide sync failed: {exc}", file=sys.stderr)
        return []


def parse_dub_lang(value: str | None) -> list[str] | None:
    if value is None:
        return None
    if value.strip().lower() == "none":
        return []
    return [code.strip() for code in value.split(",") if code.strip()]


def _export_hls_quietly(bundle: Path) -> None:
    """Add the HLS folder after export; a failure leaves the MP4 fallback in place."""
    from .hls_export import HlsExportError, export_hls

    if not (bundle / "recording.json").is_file():
        return
    try:
        report = export_hls(bundle)
    except (HlsExportError, OSError) as exc:
        print(f"Warning: HLS export skipped: {exc}", file=sys.stderr)
        return
    for problem in report.get("problems", []):
        print(f"Warning: HLS export: {problem}", file=sys.stderr)
    print(f"Exported HLS -> {bundle / 'hls'}")


def hls_command(argv: list[str]) -> int:
    """Package an exported bundle as byte-range fMP4 HLS (hls/ folder)."""
    from .hls_export import HlsExportError, export_hls

    parser = argparse.ArgumentParser(
        prog="quri-lecture-pipeline hls",
        description="Write byte-range fMP4 HLS playlists for a recording bundle.",
    )
    parser.add_argument("bundle", type=Path, help="Bundle directory containing recording.json")
    parser.add_argument(
        "--crf", type=int, default=23, help="x264 CRF when the picture is re-encoded"
    )
    parser.add_argument(
        "--reencode", action="store_true", help="Re-encode even when keyframes allow copying"
    )
    args = parser.parse_args(argv)
    try:
        report = export_hls(args.bundle, crf=args.crf, force_reencode=args.reencode)
    except HlsExportError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 1 if report.get("problems") else 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "ingest-quri":
        return ingest_quri(argv[1:])
    if argv and argv[0] == "hls":
        return hls_command(argv[1:])
    if argv and argv[0] == "dub":
        from .dub import dub

        return dub(argv[1:])
    args = build_parser().parse_args(argv)
    timeline = load_slide_timeline(args.slides_json) if args.slides_json else []
    targets = [code.strip() for code in args.target_lang.split(",") if code.strip()]
    try:
        video = resolve_video_input(args.video, args.video_url)
        if video:
            _place_video(
                video,
                args.out,
                args.source_lang,
                args.video_password or os.environ.get("ZOOM_PASSCODE") or None,
            )
        if args.slides_pdf:
            _place_slides_pdf(args.slides_pdf, args.out, args.slides_locale or args.source_lang)
    except QuriSourceError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    raw_vtt = args.vtt.read_text(encoding="utf-8")
    slide_locale = args.slides_locale or args.source_lang
    slide_documents = {slide_locale: f"slides-{slide_locale}.pdf"} if args.slides_pdf else None
    if not timeline and video and args.slides_pdf:
        timeline = _sync_local_slides(args.out, args.source_lang, slide_locale)
    bundle = _build_bundle(
        raw_vtt=raw_vtt,
        source_locale=args.source_lang,
        targets=targets,
        provider_mode=args.provider_mode,
        max_window_sec=args.max_window_sec,
        timeline=timeline,
        slide_documents=slide_documents,
    )
    bundle = _detect_bundle_layout(bundle, args.out, args.source_lang, timeline)
    out_file = export_recording_bundle(bundle, args.out)
    print(f"Exported {len(bundle.lines)} lines across {bundle.availableLocales} -> {out_file}")
    _export_hls_quietly(args.out)
    return 0


def _write_sources(args, sources, slide_docs: dict[str, str]) -> None:
    sources_file = args.out / "sources.json"
    sources_file.write_text(
        json.dumps(
            {
                "course": args.course,
                "lecture": args.lecture,
                "zoomMaterialId": sources.zoom_material_id,
                "videoMaterialId": sources.video_material_id,
                "video_provider": sources.video_provider,
                "source_type": sources.video_provider,
                "slideMaterialId": sources.slide_material_id,
                "slideDocuments": slide_docs,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _bundle_slide_documents(quri: QuriClient, sources, out: Path, slide_docs: dict[str, str]):
    """Copy each localized slide PDF into the bundle and point recording.json at that file."""
    for locale, doc in sources.slide_documents.items():
        name = f"slides-{locale}.pdf"
        if slide_docs.get(locale) == name:
            continue
        url = doc.content_url
        if not url and doc.document_id:
            detail = quri.get_json_optional(f"/v1/documents/{doc.document_id}")
            url = detail.get("content_url") if isinstance(detail, dict) else None
        if not url:
            continue
        try:
            data = quri.download(url)
        except QuriSourceError as exc:
            print(f"Warning: {exc}", file=sys.stderr)
            continue
        if not data.startswith(b"%PDF"):
            print(
                f"Warning: {locale} slides are not a PDF; keeping the Quri link.", file=sys.stderr
            )
            continue
        (out / name).write_bytes(data)
        slide_docs[locale] = name
        print(f"Downloaded slides ({locale}) -> {out / name}")


def _run_live_dub(args, sources, targets, slide_docs, slide_locale, zoom_client):
    from .cache import cache_dir_for, digest_of, read_json, write_json
    from .pipeline import DubJob, run_dub

    source = sources.video_url or ""
    marker = cache_dir_for(args.out) / "video.json"
    key = digest_of(source)
    previous = read_json(marker)
    video = None
    if isinstance(previous, dict) and previous.get("key") == key and is_http_url(source):
        candidate = args.out / previous.get("name", "")
        if candidate.is_file():
            video = candidate
            print(f"Reusing downloaded video -> {video}")
    if video is None:
        if sources.video_provider == "zoom":
            zoom = fetch_zoom_recording(
                sources.zoom_url or "",
                args.out,
                passcode=args.zoom_passcode,
                source_locale=args.source_locale,
                client=zoom_client,
                fetch_transcript=False,
            )
            if zoom.video_path is None:
                raise QuriSourceError("Zoom returned no video for this recording.")
            video = zoom.video_path
        else:
            video, _ = _place_video(
                source,
                args.out,
                args.source_locale,
                args.zoom_passcode or os.environ.get("ZOOM_PASSCODE") or None,
            )
        write_json(marker, {"key": key, "name": video.name})

    if slide_docs.get(args.source_locale) == f"slides-{args.source_locale}.pdf":
        slide_locale = args.source_locale
    pdf = args.out / f"slides-{slide_locale}.pdf"
    return run_dub(
        DubJob(
            out=args.out,
            video=video,
            source_locale=args.source_locale,
            targets=targets,
            dub_locales=parse_dub_lang(args.dub_lang),
            vtt=args.vtt,
            timeline=load_slide_timeline(args.slides_json) if args.slides_json else [],
            slide_pdf=pdf if pdf.is_file() else None,
            slide_pdf_locale=slide_locale,
            slide_material_id=sources.slide_material_id,
            slide_documents=slide_docs,
            max_window_sec=args.max_window_sec,
        )
    )


def ingest_quri(argv: list[str], *, http_client=None, zoom_client=None) -> int:
    args = build_ingest_parser().parse_args(argv)
    provider_mode = args.provider_mode or os.environ.get("PROVIDER_MODE") or "mock"
    if provider_mode not in ("mock", "gemini"):
        print(f"Unsupported PROVIDER_MODE: {provider_mode}", file=sys.stderr)
        return 2
    targets = [code.strip() for code in args.target_lang.split(",") if code.strip()]

    try:
        with QuriClient(
            args.quri_api_base,
            token=args.quri_token,
            cookie=args.quri_cookie,
            client=http_client,
        ) as quri:
            sources = discover_lecture_sources(
                quri,
                args.course,
                args.lecture,
                source_locale=args.source_locale,
                locales=targets,
                require_video=not (args.video or args.video_url),
            )
            slide_docs = sources.recording_slide_documents()
            override = resolve_video_input(args.video, args.video_url)
            if override:
                provider = classify_video_url(override) if is_http_url(override) else "local"
                sources.video_url = override
                sources.video_provider = provider
                sources.video_material_id = None
                sources.zoom_url = override if provider == "zoom" else None
                sources.zoom_material_id = None
            discovered = {
                "course": args.course,
                "lecture": args.lecture,
                "video_url": redact_video_url(sources.video_url or "") or None,
                "video_provider": sources.video_provider,
                "source_type": sources.video_provider,
                "videoMaterialId": sources.video_material_id,
                "zoomMaterialId": sources.zoom_material_id,
                "slideMaterialId": sources.slide_material_id,
                "slideDocuments": slide_docs,
            }
            if args.discover_only:
                print(json.dumps(discovered, ensure_ascii=False, indent=2))
                return 0
            print(
                f"Discovered {sources.video_provider} video link "
                f"{redact_video_url(sources.video_url or '')}; "
                f"slide material {sources.slide_material_id or 'none'}; "
                f"slide documents {slide_docs or '{}'}"
            )

            args.out.mkdir(parents=True, exist_ok=True)
            slide_locale = args.slides_locale or args.source_locale
            if args.slides_pdf:
                _place_slides_pdf(args.slides_pdf, args.out, slide_locale)
                slide_docs[slide_locale] = f"slides-{slide_locale}.pdf"
                if provider_mode == "gemini":
                    _bundle_slide_documents(quri, sources, args.out, slide_docs)
            elif provider_mode == "gemini":
                _bundle_slide_documents(quri, sources, args.out, slide_docs)
                primary = sources.primary_slides
                slide_locale = primary.locale if primary else args.source_locale
                if sources.slide_material_id is None:
                    print("Warning: no slide PDF found in lecture materials.", file=sys.stderr)
            else:
                primary = sources.primary_slides
                if primary and primary.content_url:
                    try:
                        pdf = quri.download(primary.content_url)
                        pdf_path = args.out / f"slides-{primary.locale}.pdf"
                        pdf_path.write_bytes(pdf)
                        print(f"Downloaded primary-source slides ({primary.locale}) -> {pdf_path}")
                    except QuriSourceError as exc:
                        print(f"Warning: {exc}", file=sys.stderr)
                elif sources.slide_material_id is None:
                    print("Warning: no slide PDF found in lecture materials.", file=sys.stderr)
    except QuriSourceError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if provider_mode == "gemini":
        try:
            bundle = _run_live_dub(args, sources, targets, slide_docs, slide_locale, zoom_client)
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        out_file = export_recording_bundle(bundle, args.out)
        mark_kept_lines(out_file, getattr(bundle, "_kept_english", None))
        _write_sources(args, sources, slide_docs)
        print(f"Exported {len(bundle.lines)} lines across {bundle.availableLocales} -> {out_file}")
        print(f"Media tracks: {', '.join(bundle.media)}")
        _export_hls_quietly(args.out)
        return 0

    vtt_path: Path | None = args.vtt or find_fixture_vtt(args.fixture_dir)
    raw_vtt = vtt_path.read_text(encoding="utf-8") if vtt_path else SYNTHETIC_VTT
    if vtt_path is None:
        print("Mock mode: using a synthetic transcript (Zoom is not contacted).")

    if provider_mode == "mock" and args.download_video and sources.video_url:
        try:
            _place_video(
                sources.video_url,
                args.out,
                args.source_locale,
                args.zoom_passcode or os.environ.get("ZOOM_PASSCODE") or None,
            )
        except QuriSourceError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    slides_json = args.slides_json
    if slides_json is None and args.fixture_dir and (args.fixture_dir / "slides.json").is_file():
        slides_json = args.fixture_dir / "slides.json"
    timeline = load_slide_timeline(slides_json) if slides_json else []
    if not timeline:
        timeline = _sync_local_slides(args.out, args.source_locale, slide_locale)

    bundle = _build_bundle(
        raw_vtt=raw_vtt,
        source_locale=args.source_locale,
        targets=targets,
        provider_mode=provider_mode,
        max_window_sec=args.max_window_sec,
        timeline=timeline,
        slide_material_id=sources.slide_material_id,
        slide_documents=slide_docs,
    )
    bundle = _detect_bundle_layout(bundle, args.out, args.source_locale, timeline)
    out_file = export_recording_bundle(bundle, args.out)
    _write_sources(args, sources, slide_docs)
    print(f"Exported {len(bundle.lines)} lines across {bundle.availableLocales} -> {out_file}")
    _export_hls_quietly(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
