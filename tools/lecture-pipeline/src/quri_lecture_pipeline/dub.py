"""Admin-friendly `dub` command: preflight readiness report, then run ingest-quri."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .quri_source import (
    QuriClient,
    QuriSourceError,
    discover_lecture_sources,
    find_fixture_vtt,
)
from .video_source import classify_video_url, is_http_url, redact_video_url

DEFAULT_API_BASE = "http://127.0.0.1:8001"
DEFAULT_TARGETS = "en,es,fr,ar,hi"
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

OK, WARN, MISSING = "[OK]", "[WARN]", "[MISSING]"


@dataclass
class Check:
    status: str
    label: str
    detail: str
    hints: list[str] = field(default_factory=list)


def find_repo_root(start: Path | None = None) -> Path | None:
    """Walk up from the cwd (and this package) looking for the open-quri repo root."""
    starts = [start] if start else [Path.cwd(), Path(__file__).resolve().parent]
    for base in starts:
        for candidate in [base, *base.parents]:
            if (candidate / "apps" / "demo-api").is_dir() and (
                candidate / "tools" / "lecture-pipeline"
            ).is_dir():
                return candidate
    return None


def default_out_dir(course: str, lecture: str) -> Path:
    root = find_repo_root()
    if root is not None:
        return root / "apps" / "demo-api" / "data" / "recordings" / course / lecture
    return Path("recordings") / course / lecture


def build_dub_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quri-lecture-pipeline dub",
        description=(
            "Admin command: check that a target lecture is ready for dubbing (console "
            "readiness report), then build its recording.json bundle with ingest-quri."
        ),
    )
    parser.add_argument("--course", required=True, help="Course slug")
    parser.add_argument("--lecture", required=True, help="Lecture slug")
    parser.add_argument(
        "--quri-api-base",
        default=None,
        help=f"OpenQuri API base (default: QURI_API_BASE or {DEFAULT_API_BASE})",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help=(
            "Output bundle directory (default: apps/demo-api/data/recordings/<course>/<lecture> "
            "in this repo, else ./recordings/<course>/<lecture>)"
        ),
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Only print the readiness report (exit 0 if ready, 1 if something is missing)",
    )
    parser.add_argument("--source-locale", default="ja", help="Primary source locale (default: ja)")
    parser.add_argument(
        "--target-lang",
        default=DEFAULT_TARGETS,
        help=f"Comma-separated target locales (default: {DEFAULT_TARGETS})",
    )
    parser.add_argument(
        "--provider-mode",
        default=None,
        choices=["mock", "gemini"],
        help="Provider mode (default: PROVIDER_MODE env or mock)",
    )
    parser.add_argument("--quri-token", default=None, help="Bearer token (default: QURI_API_TOKEN)")
    parser.add_argument("--quri-cookie", default=None, help="Session cookie header for live Quri")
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
    parser.add_argument("--video", default=None, help="Lecture video: local file or http(s) URL")
    parser.add_argument(
        "--video-url", default=None, help="Lecture video URL (same as --video <url>)"
    )
    parser.add_argument("--slides-pdf", default=None, help="Slide PDF: local file or http(s) URL")
    parser.add_argument(
        "--slides-locale", default=None, help="Language of --slides-pdf (default: source locale)"
    )
    parser.add_argument(
        "--fixture-dir",
        type=Path,
        default=None,
        help="Local fixtures (*.vtt, slides.json) used in mock mode instead of Zoom",
    )
    parser.add_argument(
        "--download-video",
        action="store_true",
        help="Also download the discovered/given video into the bundle in mock mode",
    )
    parser.add_argument("--max-window-sec", type=float, default=15.0)
    return parser


def _add_lecture_hints(course: str, lecture: str) -> list[str]:
    return [
        "How to add a lecture in local demo-api (there is no admin upload page or upload API):",
        "  1. Edit apps/demo-api/data/materials/manifest.json and add the course/lecture entry, e.g.",
        f'     {{"slug": "{course}", "title": "...", "lectures": [{{"slug": "{lecture}", '
        '"title": "...", "materials": [{"title": "...", "file": "notes.md"}]}]}',
        "  2. Put the referenced .txt/.md material files in apps/demo-api/data/materials/",
        "  3. Rebuild the index (from apps/demo-api):",
        "     uv run python scripts/build_index.py --materials-dir data/materials --output data/index.sqlite",
        "  4. Restart demo-api (pnpm dev). See apps/demo-api/README.md, '教材索引（index.sqlite）の作り方'.",
        "On live Quri, the course and lecture are created in Quri's own course setup by its admins.",
        "Or check the slug spelling against the available courses/lectures listed above.",
    ]


def _list_available(quri: QuriClient, course: str) -> list[str]:
    """Best-effort list of courses/lectures the API knows about."""
    lines: list[str] = []
    try:
        lectures = quri.get_json_optional(f"/v1/courses/{course}/lectures")
    except QuriSourceError:
        lectures = None
    if isinstance(lectures, list):
        slugs = [str(x.get("slug")) for x in lectures if isinstance(x, dict) and x.get("slug")]
        lines.append(f"Lectures in course '{course}': {', '.join(slugs) or '(none)'}")
    try:
        courses = quri.get_json_optional("/me/courses")
    except QuriSourceError:
        courses = None
    if isinstance(courses, list):
        parts = []
        for c in courses:
            if not isinstance(c, dict) or not c.get("slug"):
                continue
            lecs = c.get("lectures")
            lec_slugs = (
                [str(x.get("slug")) for x in lecs if isinstance(x, dict) and x.get("slug")]
                if isinstance(lecs, list)
                else []
            )
            parts.append(f"{c['slug']} ({', '.join(lec_slugs) or 'no lectures'})")
        if parts:
            lines.append("Available courses: " + "; ".join(parts))
    return lines


def _probe(quri: QuriClient, path: str) -> int | None:
    """Return HTTP status for a GET, or None if the API cannot be reached."""
    try:
        response = quri._client.get(quri._url(path), headers=quri._headers)
    except httpx.HTTPError:
        return None
    return response.status_code


def preflight(args: argparse.Namespace, *, http_client=None) -> tuple[list[Check], dict]:
    checks: list[Check] = []
    info: dict = {"video_provider": None, "video_url": None}
    api_base = args.quri_api_base
    provider_mode = args.provider_mode
    course, lecture = args.course, args.lecture

    # 1. API & lecture lookup
    lecture_found = False
    sources = None
    targets = [c.strip() for c in args.target_lang.split(",") if c.strip()]
    with QuriClient(
        api_base, token=args.quri_token, cookie=args.quri_cookie, client=http_client
    ) as quri:
        status = _probe(quri, f"/v1/courses/{course}/lectures/{lecture}")
        if status in (404, 405):
            # Some deployments may not expose the lecture detail route; the materials
            # listing is what ingest-quri itself relies on.
            materials_status = _probe(quri, f"/v1/courses/{course}/lectures/{lecture}/materials")
            if materials_status is not None and materials_status < 400:
                status = materials_status
        if status is None:
            checks.append(
                Check(
                    MISSING,
                    "Quri API",
                    f"Could not reach the Quri API at {api_base}.",
                    [
                        "Start the local stack from the repo root with: pnpm dev",
                        "(demo-api listens on http://127.0.0.1:8001; pnpm dev only starts demo-api when uv,",
                        "an LLM API key, and apps/demo-api/data/index.sqlite are present, otherwise it runs",
                        "MSW mock mode with no API), or point at a running API with",
                        "--quri-api-base <url> or the QURI_API_BASE environment variable.",
                    ],
                )
            )
        elif status in (401, 403):
            checks.append(
                Check(
                    MISSING,
                    "Quri API",
                    f"Quri API at {api_base} returned HTTP {status} (not authorized).",
                    ["Pass --quri-token (or set QURI_API_TOKEN) or --quri-cookie for live Quri."],
                )
            )
        else:
            if status == 404:
                course_status = _probe(quri, f"/v1/courses/{course}")
                what = (
                    f"Course '{course}' was not found on {api_base}."
                    if course_status == 404
                    else f"Lecture '{lecture}' was not found in course '{course}' on {api_base}."
                )
                checks.append(
                    Check(
                        MISSING,
                        "Lecture lookup",
                        what,
                        _list_available(quri, course) + _add_lecture_hints(course, lecture),
                    )
                )
            elif status >= 400:
                checks.append(
                    Check(
                        MISSING,
                        "Lecture lookup",
                        f"Quri API returned HTTP {status} for {course}/{lecture}.",
                    )
                )
            else:
                lecture_found = True
                checks.append(
                    Check(OK, "Quri API & lecture", f"{course}/{lecture} found on {api_base}.")
                )

            if lecture_found:
                try:
                    sources = discover_lecture_sources(
                        quri,
                        course,
                        lecture,
                        source_locale=args.source_locale,
                        locales=targets,
                        require_video=False,
                    )
                except QuriSourceError as exc:
                    checks.append(Check(MISSING, "Lecture materials", str(exc)))

    # 2. Video link
    override = None
    try:
        from .cli import resolve_video_input

        override = resolve_video_input(args.video, args.video_url)
    except QuriSourceError as exc:
        checks.append(Check(MISSING, "Video link", str(exc)))

    video_url = None
    if override:
        if is_http_url(override):
            video_url = override
            provider = classify_video_url(override) or "generic"
            checks.append(
                Check(
                    OK,
                    "Video link",
                    f"{provider} video from the command line: {redact_video_url(override)}",
                )
            )
        elif Path(override).is_file():
            provider = "local"
            video_url = override
            checks.append(Check(OK, "Video link", f"local video file {override}"))
        else:
            provider = None
            checks.append(Check(MISSING, "Video link", f"Video file not found: {override}"))
    elif sources is not None and sources.video_url:
        provider = sources.video_provider
        video_url = sources.video_url
        checks.append(
            Check(
                OK,
                "Video link",
                f"{provider} link posted in the lecture materials: {redact_video_url(video_url)}",
            )
        )
    else:
        provider = None
        if lecture_found and sources is not None:
            checks.append(
                Check(
                    MISSING,
                    "Video link",
                    "No Zoom/YouTube/Vimeo/direct video link found in this lecture's materials.",
                    [
                        "Pass the recording on the command line: --video <path> or --video-url <url>",
                        "(Zoom, YouTube, Vimeo, or a direct .mp4/.webm/.mov file).",
                        "On live Quri, an admin can post the recording as an external link material on the lecture.",
                        "Local demo-api builds its catalog from apps/demo-api/data/materials/manifest.json,",
                        "which only supports .txt/.md file materials (no link materials), so for local demo-api",
                        "use --video / --video-url.",
                    ],
                )
            )
    info["video_provider"] = provider
    info["video_url"] = video_url

    # 3. Slide PDF
    if args.slides_pdf:
        if is_http_url(args.slides_pdf) or Path(args.slides_pdf).is_file():
            checks.append(
                Check(OK, "Slide PDF", f"slides from the command line: {args.slides_pdf}")
            )
        else:
            checks.append(Check(MISSING, "Slide PDF", f"Slides PDF not found: {args.slides_pdf}"))
    elif sources is not None and sources.slide_material_id:
        primary = sources.primary_slides
        loc = primary.locale if primary else "?"
        checks.append(
            Check(OK, "Slide PDF", f"slide material {sources.slide_material_id} ({loc}).")
        )
    elif lecture_found and sources is not None:
        checks.append(
            Check(
                WARN,
                "Slide PDF",
                "No slide PDF found for this lecture. The pipeline will still run, but slide-grounded",
                [
                    "translation and slide/speaker-box detection work best with the lecture slides.",
                    "Pass --slides-pdf <path-or-url>. On live Quri, upload the slide PDF as a lecture material.",
                    "Local demo-api's manifest only indexes .txt/.md, so pass --slides-pdf there.",
                ],
            )
        )

    # 4. Transcript / ASR
    if args.vtt is not None:
        if args.vtt.is_file():
            checks.append(Check(OK, "Transcript", f"using --vtt {args.vtt} (ASR skipped)"))
        else:
            checks.append(Check(MISSING, "Transcript", f"--vtt file not found: {args.vtt}"))
    elif provider_mode == "mock":
        fixture = find_fixture_vtt(args.fixture_dir)
        if fixture:
            checks.append(Check(OK, "Transcript", f"mock mode: using fixture {fixture}"))
        else:
            checks.append(
                Check(
                    WARN,
                    "Transcript",
                    "Mock mode: using a fixture/synthetic transcript (fine for testing).",
                )
            )

    # 5. Provider & credentials
    if provider_mode == "gemini":
        checks.extend(_live_checks(args, targets))
    elif provider_mode == "mock":
        checks.append(Check(OK, "Provider", "mock mode (no API key needed)."))
    else:
        checks.append(
            Check(
                MISSING,
                "Provider",
                f"Unsupported provider mode '{provider_mode}'.",
                ["Use mock or gemini."],
            )
        )

    return checks, info


def _live_checks(args: argparse.Namespace, targets: list[str]) -> list[Check]:
    from .cli import parse_dub_lang
    from .gpu.asr_engine import ASR_LANGUAGES
    from .gpu.tts_engine import TTS_LANGUAGES
    from .gpu_client import GpuClient, GpuError, gpu_token, resolve_endpoint
    from .pipeline import plan_voice_locales
    from .translate import translation_backend, vertex_configured

    checks: list[Check] = []
    backend = translation_backend()
    has_key = bool(os.environ.get("GEMINI_API_KEY"))
    has_vertex = vertex_configured()
    if backend not in ("auto", "ai-studio", "vertex"):
        checks.append(
            Check(MISSING, "Provider", "QURI_TRANSLATE_BACKEND must be auto, ai-studio or vertex.")
        )
    elif has_key and backend != "vertex":
        extra = " (Vertex AI fallback configured)" if has_vertex and backend == "auto" else ""
        checks.append(Check(OK, "Provider", f"gemini mode; GEMINI_API_KEY is set{extra}."))
    elif has_vertex and backend != "ai-studio":
        checks.append(Check(OK, "Provider", "gemini mode; using Vertex AI credentials."))
    else:
        checks.append(
            Check(
                MISSING,
                "Provider",
                "gemini mode needs GEMINI_API_KEY, which is not set.",
                [
                    "Export GEMINI_API_KEY=... (never commit it), or configure Vertex AI with",
                    "VERTEX_SA_JSON or GOOGLE_APPLICATION_CREDENTIALS, or run with --provider-mode mock.",
                ],
            )
        )

    missing_tools = [t for t in ("ffmpeg", "ffprobe") if not shutil.which(t)]
    if missing_tools:
        checks.append(
            Check(
                MISSING,
                "ffmpeg",
                f"{', '.join(missing_tools)} not found on PATH.",
                ["Install FFmpeg (e.g. apt install ffmpeg or brew install ffmpeg)."],
            )
        )
    else:
        checks.append(Check(OK, "ffmpeg", "ffmpeg and ffprobe found."))
    if not shutil.which("pdftoppm"):
        checks.append(
            Check(
                WARN,
                "Slide sync",
                "pdftoppm not found; slide sync will be skipped.",
                ["Install poppler-utils to enable slide sync."],
            )
        )

    use_asr = args.vtt is None
    source = args.source_locale.lower().split("-")[0]
    if use_asr and source not in ASR_LANGUAGES:
        checks.append(
            Check(
                MISSING,
                "Transcript",
                f"Cohere Transcribe does not support source locale '{args.source_locale}'.",
                [f"Supported: {', '.join(ASR_LANGUAGES)}. Or opt in to a transcript with --vtt."],
            )
        )

    requested = parse_dub_lang(args.dub_lang)
    voiced, unsupported = plan_voice_locales(targets, args.source_locale, requested)
    if unsupported:
        checks.append(
            Check(
                WARN,
                "Voice",
                f"IndexTTS-2.5 cannot voice {', '.join(unsupported)}; transcript only.",
                [f"Voice languages: {', '.join(TTS_LANGUAGES)}."],
            )
        )
    if voiced:
        checks.append(Check(OK, "Voice", f"cloning voices for {', '.join(voiced)}."))
    elif not unsupported:
        checks.append(Check(WARN, "Voice", "no locales selected for voicing; transcripts only."))

    if not use_asr and not voiced:
        return checks

    label = "GPU (ASR + TTS)" if use_asr else "GPU (TTS)"
    token = gpu_token()
    health: dict | None = None
    endpoint = None
    try:
        endpoint = resolve_endpoint()
    except GpuError as exc:
        checks.append(Check(MISSING, label, str(exc)))
    if len(token) < 16:
        checks.append(
            Check(
                MISSING,
                "GPU token",
                "QURI_GPU_TOKEN is missing or shorter than 16 characters.",
                ["Use the same QURI_GPU_TOKEN stored in the quri-lecture-gpu Modal secret."],
            )
        )
    if endpoint and len(token) >= 16:
        try:
            with GpuClient(endpoint, token) as client:
                health = client.health()
        except (GpuError, httpx.HTTPError, ValueError) as exc:
            checks.append(
                Check(MISSING, label, f"GPU endpoint is not reachable ({type(exc).__name__}).")
            )
        else:
            checks.append(Check(OK, label, f"{health.get('app') or 'endpoint'} is reachable."))
            if use_asr and source in ASR_LANGUAGES:
                checks.append(
                    Check(OK, "Transcript", "Cohere Transcribe ASR + pyannote diarization on GPU.")
                )
            supported = health.get("tts_languages") or ["en"]
            blocked = [c for c in voiced if c not in supported]
            if blocked:
                checks.append(
                    Check(
                        MISSING,
                        "Voice",
                        f"This GPU endpoint cannot voice {', '.join(blocked)}.",
                        ["Deploy tools/lecture-pipeline/modal_app.py or limit --dub-lang."],
                    )
                )
    if use_asr and health is None:
        checks.append(
            Check(
                MISSING,
                "Transcript",
                "GPU ASR is unavailable, and there is no fallback to Zoom or VTT text.",
                [
                    "Fix the GPU items above, or explicitly opt in to a transcript with --vtt <path>."
                ],
            )
        )

    if use_asr:
        hf_local = bool(os.environ.get("HF_TOKEN"))
        hf_remote = health.get("hf_token") if health else None
        if hf_remote is True:
            checks.append(Check(OK, "HF token", "HF_TOKEN is configured on the GPU app."))
        elif hf_remote is False:
            checks.append(
                Check(
                    MISSING,
                    "HF token",
                    "The GPU app has no HF_TOKEN for pyannote diarization.",
                    ["Add HF_TOKEN to the quri-lecture-gpu Modal secret and redeploy."],
                )
            )
        elif hf_local:
            checks.append(
                Check(
                    WARN,
                    "HF token",
                    "HF_TOKEN is set locally; it must also be in the Modal secret.",
                )
            )
        elif health is not None:
            checks.append(
                Check(
                    WARN,
                    "HF token",
                    "Could not confirm HF_TOKEN on this GPU endpoint.",
                    ["pyannote diarization needs HF_TOKEN in the endpoint's Modal secret."],
                )
            )
        else:
            checks.append(
                Check(
                    MISSING,
                    "HF token",
                    "HF_TOKEN for pyannote diarization could not be confirmed.",
                    ["Store HF_TOKEN in the quri-lecture-gpu Modal secret."],
                )
            )
    return checks


def print_report(args: argparse.Namespace, checks: list[Check], out: Path) -> int:
    print(f"OpenQuri dub preflight: course={args.course} lecture={args.lecture}")
    print(f"  API: {args.quri_api_base}   provider: {args.provider_mode}   output: {out}")
    print("-" * 72)
    for c in checks:
        print(f"{c.status:<9} {c.label}: {c.detail}")
        for hint in c.hints:
            print(f"          {hint}")
    print("-" * 72)
    missing = sum(1 for c in checks if c.status == MISSING)
    warnings = sum(1 for c in checks if c.status == WARN)
    if missing:
        print(
            f"Cannot run yet ({missing} missing item(s)). Fix the [MISSING] items above and re-run."
        )
        return 1
    suffix = f" ({warnings} warning(s))" if warnings else ""
    print(f"Ready to run{suffix}.")
    return 0


def dub(argv: list[str], *, http_client=None, zoom_client=None) -> int:
    argv = [a for a in argv if a != "--"]
    args = build_dub_parser().parse_args(argv)
    args.quri_api_base = (
        args.quri_api_base or os.environ.get("QURI_API_BASE") or DEFAULT_API_BASE
    ).rstrip("/")
    args.provider_mode = args.provider_mode or os.environ.get("PROVIDER_MODE") or "mock"
    for slug in (args.course, args.lecture):
        if not _SLUG_RE.match(slug):
            print(f"[MISSING] Invalid slug '{slug}': use letters, digits, '-', '_' or '.'.")
            return 1
    out = args.out or default_out_dir(args.course, args.lecture)

    checks, _info = preflight(args, http_client=http_client)
    rc = print_report(args, checks, out)
    if rc != 0 or args.check:
        if rc == 0:
            print("Check only (--check): nothing was written.")
        return rc

    from .cli import ingest_quri

    ingest_args = [
        "--quri-api-base",
        args.quri_api_base,
        "--course",
        args.course,
        "--lecture",
        args.lecture,
        "--out",
        str(out),
        "--source-locale",
        args.source_locale,
        "--target-lang",
        args.target_lang,
        "--provider-mode",
        args.provider_mode,
        "--max-window-sec",
        str(args.max_window_sec),
    ]
    for flag, value in (
        ("--quri-token", args.quri_token),
        ("--quri-cookie", args.quri_cookie),
        ("--zoom-passcode", args.zoom_passcode),
        ("--vtt", args.vtt),
        ("--dub-lang", args.dub_lang),
        ("--slides-locale", args.slides_locale),
        ("--slides-json", args.slides_json),
        ("--video", args.video),
        ("--video-url", args.video_url),
        ("--slides-pdf", args.slides_pdf),
        ("--fixture-dir", args.fixture_dir),
    ):
        if value is not None:
            ingest_args += [flag, str(value)]
    if args.download_video:
        ingest_args.append("--download-video")

    print()
    print(f"Running dubbing pipeline for {args.course}/{args.lecture} ...")
    try:
        rc = ingest_quri(ingest_args, http_client=http_client, zoom_client=zoom_client)
    except Exception as exc:  # keep admin output free of tracebacks
        print(f"Error: dubbing failed: {exc}", file=sys.stderr)
        return 1
    if rc != 0:
        return rc
    print(f"Wrote recording bundle -> {out / 'recording.json'}")
    page = f"http://localhost:5173/courses/{args.course}/lectures/{args.lecture}"
    print(f"Preview: {page} (with pnpm dev running; recording player at {page}/recording)")
    root = find_repo_root()
    expected = default_out_dir(args.course, args.lecture)
    if root is not None and out.resolve() != expected.resolve():
        print(
            f"Note: demo-api serves bundles from {expected}; copy this bundle there to preview it."
        )
    return 0
