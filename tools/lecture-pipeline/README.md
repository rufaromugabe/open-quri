# quri-lecture-pipeline

Builds locale-agnostic OpenQuri `recording.json` bundles. `dub` and `ingest-quri` with
`--provider-mode gemini` run the full pipeline: GPU ASR and diarization, slide sync, Gemini
translation and cloned-voice dubbing. `modal_app.py` is the GPU app to deploy on Modal.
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
- The standalone command requires `--vtt` and writes transcripts only. Use `pnpm dub` for dubbing.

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
- With `--provider-mode gemini`, the video is downloaded and transcribed by the GPU app. `--vtt`
  is an explicit opt-in that skips ASR.

## English speech stays original

After transcription I check every line for speech that is already English. The check only
looks at the transcript text. English speech in a Japanese lecture usually comes out in Latin
letters without spaces, sometimes with fillers such as あの or えっと mixed in.

When a long enough stretch is English, I do not voice those lines. In every dubbed language I
put the speaker's original audio there, at the original time, with short fades at the joins and
the level matched to the dub around it. English words inside a Japanese sentence, and single
names or product names, are still dubbed with that sentence. If the source language itself uses
Latin letters, I only keep a line when it is clearly English rather than Spanish, French or
another language; when the text cannot decide, the line is dubbed as usual.

For kept lines I restore the spaces in the source text and keep all of its characters. The
English captions use the same words, without Japanese characters or um/uh fillers, with tidied
capitals and punctuation. Other languages are translated as usual. Kept lines are marked with
`keepOriginalAudio: true` in `recording.json`, and the run prints the kept stretches with their
times so they can be checked.

## Development

```bash
uv run --extra dev pytest -q
uv run --extra dev ruff check .
uv run --extra dev ruff format --check .
```

## Original sounds without speech

Dubs are silent between the dubbed lines, so music, a jingle, a sound from a video or demo,
or applause in the original is lost. I look for those sounds in the original recording and put
them back in every dub at the same time.

A candidate is a stretch where Silero VAD hears no speech (padded at both edges) and the level
is clearly above the recording's own noise floor, for at least 1 second. YAMNet then labels it.
I keep only clear music, jingles, sound or demo effects and applause. Typing, clicks, coughs,
breathing, laughter, hum, static, room noise, notification sounds, singing or any voice, and
anything uncertain are left out. Voices are never separated from mixed audio, so a sound with
speech over it is not restored.

In the dub a sound only plays where the dubbed voice is also silent. If a dubbed line runs into
it, the sound is trimmed and faded. It gets short fades, the level of the original relative to
the speech, and never overlaps a kept English stretch. The run prints the restored sounds with
their times and kind.

This step is optional. Install it with `uv sync --extra sounds` (ONNX Runtime, MIT). Without it
the run prints `Original sounds: skipped, ...` and dubs as before. The model weights are
downloaded on first use into `~/.cache/quri-lecture-pipeline/models` (or `$QURI_MODEL_CACHE`)
and checked by SHA-256.
