"""CLI entry point for building OpenQuri multilingual lecture recording bundles."""

from __future__ import annotations

import argparse
from pathlib import Path

from .export import build_recording_bundle, export_recording_bundle
from .slides import load_slide_timeline
from .translate import TranslationConfig, translate_cues
from .vtt import parse_vtt, split_long_cues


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


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    raw_vtt = args.vtt.read_text(encoding="utf-8")
    cues = split_long_cues(parse_vtt(raw_vtt), max_window_sec=args.max_window_sec)
    timeline = load_slide_timeline(args.slides_json) if args.slides_json else []

    targets = [code.strip() for code in args.target_lang.split(",") if code.strip()]
    cfg = TranslationConfig(provider_mode=args.provider_mode, source_locale=args.source_lang)

    translations: dict[str, list[str]] = {}
    media_urls: dict[str, str] = {args.source_lang: f"original-{args.source_lang}.mp4"}
    for target in targets:
        if target == args.source_lang:
            continue
        translations[target] = translate_cues(cues, target_locale=target, config=cfg)
        media_urls[target] = f"dubbed-{target}.mp4"

    bundle = build_recording_bundle(
        source_locale=args.source_lang,
        cues=cues,
        translations=translations,
        slide_timeline=timeline,
        media_urls=media_urls,
    )
    out_file = export_recording_bundle(bundle, args.out)
    print(f"Exported {len(bundle.lines)} lines across {bundle.availableLocales} -> {out_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
