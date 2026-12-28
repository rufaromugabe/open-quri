"""CLI entry point for building OpenQuri multilingual lecture recording bundles."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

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
        "--vtt", type=Path, default=None, help="Use this transcript instead of Zoom's"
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
        media_urls[target] = f"dubbed-{target}.mp4"
    return build_recording_bundle(
        source_locale=source_locale,
        cues=cues,
        translations=translations,
        slide_timeline=timeline,
        media_urls=media_urls,
        slide_material_id=slide_material_id,
        slide_documents=slide_documents,
    )


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "ingest-quri":
        return ingest_quri(argv[1:])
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
            _place_slides_pdf(args.slides_pdf, args.out, args.source_lang)
    except QuriSourceError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    raw_vtt = args.vtt.read_text(encoding="utf-8")
    if not timeline and (video or args.slides_pdf):
        # No slide timeline given: keep every line on page 1 (contract requires slidePage >= 1).
        end = max((c.end for c in parse_vtt(raw_vtt)), default=0.0)
        timeline = [SlideSegment(start=0.0, end=end, page=1)]
    bundle = _build_bundle(
        raw_vtt=raw_vtt,
        source_locale=args.source_lang,
        targets=targets,
        provider_mode=args.provider_mode,
        max_window_sec=args.max_window_sec,
        timeline=timeline,
    )
    bundle = _detect_bundle_layout(bundle, args.out, args.source_lang, timeline)
    out_file = export_recording_bundle(bundle, args.out)
    print(f"Exported {len(bundle.lines)} lines across {bundle.availableLocales} -> {out_file}")
    return 0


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
            if args.slides_pdf:
                _place_slides_pdf(args.slides_pdf, args.out, args.source_locale)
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

    vtt_path: Path | None = args.vtt
    if provider_mode == "mock":
        vtt_path = vtt_path or find_fixture_vtt(args.fixture_dir)
        raw_vtt = vtt_path.read_text(encoding="utf-8") if vtt_path else SYNTHETIC_VTT
        if vtt_path is None:
            print("Mock mode: using a synthetic transcript (Zoom is not contacted).")
    else:
        if vtt_path is None and sources.video_provider == "zoom":
            try:
                zoom = fetch_zoom_recording(
                    sources.zoom_url or "",
                    args.out,
                    passcode=args.zoom_passcode,
                    source_locale=args.source_locale,
                    client=zoom_client,
                )
            except QuriSourceError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            vtt_path = zoom.transcript_path
            if vtt_path is None:
                print(
                    "Error: Zoom returned no transcript. Run ASR or pass --vtt.",
                    file=sys.stderr,
                )
                return 1
        elif vtt_path is None:
            try:
                _place_video(
                    sources.video_url or "",
                    args.out,
                    args.source_locale,
                    args.zoom_passcode or os.environ.get("ZOOM_PASSCODE") or None,
                )
            except QuriSourceError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            print(
                f"Error: {sources.video_provider} videos have no Zoom transcript. "
                "Run ASR on the downloaded video or pass --vtt.",
                file=sys.stderr,
            )
            return 1
        raw_vtt = vtt_path.read_text(encoding="utf-8")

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
        # No slide timeline given: keep every line on page 1 (contract requires slidePage >= 1).
        end = max((c.end for c in parse_vtt(raw_vtt)), default=0.0)
        timeline = [SlideSegment(start=0.0, end=end, page=1)]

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
    print(f"Exported {len(bundle.lines)} lines across {bundle.availableLocales} -> {out_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
