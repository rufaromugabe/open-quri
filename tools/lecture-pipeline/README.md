# quri-lecture-pipeline

Builds locale-agnostic OpenQuri `recording.json` bundles from a WebVTT transcript and slides.
See the root [README](../../README.md) for the full walkthrough.

## Video sources

Besides local files and Zoom cloud recordings, the pipeline accepts video URLs:

| Provider | Examples | How it is downloaded |
| --- | --- | --- |
| `zoom` | `zoom.us/rec/share/...`, `zoom.us/rec/play/...` | Zoom player API in `ingest-quri` (also fetches the transcript); `yt-dlp` when passed via `--video` |
| `youtube` | `youtube.com/watch?v=...`, `youtu.be/...`, `youtube.com/live/...`, `youtube.com/embed/...` | `yt-dlp` (MP4) |
| `vimeo` | `vimeo.com/...`, `player.vimeo.com/...` | `yt-dlp` (MP4) |
| `direct` | any URL ending in `.mp4`, `.m4v`, `.mov`, `.webm`, `.mkv` | streamed over HTTP |
| `generic` | any other `http(s)` URL passed explicitly (e.g. OCW pages) | `yt-dlp` (MP4) |

`yt-dlp` is only needed for non-direct URLs: `uv pip install yt-dlp` (or `pip install yt-dlp`).
For password-protected videos pass `--video-password` (or `--zoom-passcode` / `ZOOM_PASSCODE` in `ingest-quri`).

### Local transcript + video URL + slides PDF

```bash
cd tools/lecture-pipeline
uv run quri-lecture-pipeline \
  --vtt lecture.vtt \
  --video "https://www.youtube.com/watch?v=<id>" \
  --slides-pdf slides.pdf \
  --source-lang ja --target-lang en,es,fr,ar,hi \
  --out ./bundle
```

- `--video` takes a local file or an `http(s)` URL; `--video-url` is an explicit alias for a URL.
- `--slides-pdf` takes a local PDF or an `http(s)` PDF URL.
- The video is saved as `original-<source-lang>.<ext>` and the PDF as `slides-<source-lang>.pdf` in the bundle.
- `--vtt` is still required: the bundle is built from the transcript.

Other examples:

```bash
# Direct MP4 link
uv run quri-lecture-pipeline --vtt lecture.vtt --video-url https://cdn.example.org/lecture01.mp4 --out ./bundle

# Local video file (unchanged behaviour apart from copying it into the bundle)
uv run quri-lecture-pipeline --vtt lecture.vtt --video ./lecture01.mp4 --out ./bundle
```

### Auto-discovery from Quri (`ingest-quri`)

`ingest-quri` scans the lecture's `link` materials and recognises Zoom, YouTube, Vimeo, and direct
video file links. If several video links exist, Zoom is preferred. `--discover-only` prints JSON with
`video_url` (passcode redacted), `video_provider`, and `source_type`.

```bash
uv run quri-lecture-pipeline ingest-quri \
  --quri-api-base http://127.0.0.1:8001 \
  --course ml-basics --lecture nn \
  --discover-only --out ./bundle
```

- `--video` / `--video-url` override the discovered link (useful when the lecture has no video link).
- `--slides-pdf` overrides the discovered slide PDF (local file or URL).
- Mock mode (default) never downloads video unless you add `--download-video`.
- With `--provider-mode gemini`, Zoom links are resolved as before (MP4 + transcript). Other
  providers are downloaded, but they carry no Zoom transcript, so pass `--vtt` (or run ASR on the
  downloaded video).

## Development

```bash
uv run --extra dev pytest -q
uv run --extra dev ruff check .
uv run --extra dev ruff format --check .
```
