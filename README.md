# open-quri — Multilingual Lecture Recordings & Slide-Synced Dubbing

## Final Assignment Work

**Project Brief:** PJTg01 — Multilingual Learning Experience on Quri (Matsuo-Iwasawa Lab, AIE 2026)  
**Primary Theme:** Theme 2 — Materials and lecture recordings in your language (with Theme 1 alignment: machine-translation indicators, one-click original comparison, and full RTL support)  
**Author:** Rufaro Mugabe (`@rufaromugabe`)

## Demo Video

**[Watch / Download Demo Video (3:06, 1080p MP4)](https://github.com/rufaromugabe/open-quri/releases/download/demo-v1/openquri-promo.mp4)** · [Release page (`demo-v1`)](https://github.com/rufaromugabe/open-quri/releases/tag/demo-v1)

The video shows Japanese to English and Spanish live playback in the unified 16:9 player, transcript search, mobile fullscreen, the 4-stage dubbing pipeline in sync with the narration, and the cost and benchmark numbers.

The video is attached to the GitHub Release and is not committed to this repository. The public lecture clip in it is from the University of Tokyo OpenCourseWare course *Introduction to Data Mining* (Prof. Junichiro Mori), licensed CC BY-NC-ND. It is shown for demonstration only and is not part of this Apache-2.0 source tree.

## How to Test It

Requirements: Node.js 24 or newer and pnpm 9 or newer (`corepack enable` provides pnpm). No API keys are needed for the steps below.

### 1. Local quickstart (with seeded demo course)

```bash
git clone https://github.com/rufaromugabe/open-quri.git
cd open-quri
pnpm install
pnpm dev
```

`pnpm dev` runs the learning-app `predev` script first, which seeds the Apache-2.0 40-second `OpenQuri Demo Course` recording (Japanese source audio plus dubbed tracks, slide PDFs, and transcripts in `ja`, `en`, `es`, `fr`, `ar`, and `hi`) if it is missing. To copy or reset the seed files by hand, run `pnpm seed`.

Without demo-api settings (no `uv`, API key, or materials index), `pnpm dev` starts the app in MSW mock mode, which is enough for this walkthrough. `pnpm dev:mock` starts the same mock mode directly.

Open http://localhost:5173/courses/openquri-demo/lectures/demo-lecture

### UTokyo lecture from my demo video

In the default mock mode, my fork also lists **UTokyo OCW: データマイニング入門 2018** next to the demo course. Open **Unit 1-4: データサイエンスとは (Data Science)** to find a link to the original video, which plays on UTokyo's site in Japanese. The course appears without downloading anything, and I didn't add it to courses served by demo-api.

To open the Japanese slides inside the app, run this and reload the lecture page:

```bash
pnpm fetch:utokyo-slides
```

The command downloads the original PDF from UTokyo (1.1 MB) and checks it before saving it to a git-ignored folder. Running it again skips the download. Until you run it, the slides item links to UTokyo's page.

Credit: [UTokyo Online Education, Introduction to Data Mining 2018](https://ch.u-tokyo.ac.jp/series/?id=pwtVla8GhGge), Prof. Junichiro Mori. The slides are licensed under [CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/). I don't include the slides or video in this repository, and that lecture is not covered by my code's Apache-2.0 licence.

### 2. What to test in the browser (5-minute walkthrough)

1. **Open the recording.** Go to `OpenQuri Demo Course` and open the demo lecture. Its Course Material page lists the slides and the posted recording link `講義録画（Zoom）`. Click **Watch recording** on the **Lecture recording (multilingual)** card. You can also open http://localhost:5173/courses/openquri-demo/lectures/demo-lecture/recording directly.
2. **Switch the display language.** Open **Settings** from the profile menu at the bottom left and pick `日本語`, `English`, `Español`, `Français`, `العربية`, or `हिन्दी` under **Language**. Check that the unified 16:9 lecture video, dubbed audio, translated slides, and captions all change to that language, and that the playback position is kept. With `العربية`, the UI and transcript should render right-to-left.
3. **Search the transcript.** Type a keyword in the **Search transcript…** box, for example `language` in English, `idioma` in Spanish, or `言語` in Japanese. Click a matching timestamp and check that playback jumps to that moment.
4. **Mobile fullscreen.** Open the browser dev tools, switch to a mobile viewport about `360px` wide, and tap the **Fullscreen** button on the player. The 16:9 stage should fill the screen with the dubbed audio, translated slides, and captions still in sync. Tap again to exit.

### 3. Docker Compose (optional one-command deploy test)

```bash
docker compose up --build
```

Open http://localhost:8080/courses/openquri-demo/lectures/demo-lecture

The image serves the app in mock mode with the seeded demo, with no API keys and no backend. It builds on amd64 and arm64. Set `OPENQURI_PORT` to use a different host port.

### 4. Automated tests

Frontend (Vitest unit tests across the workspace):

```bash
pnpm test
```

Python lecture pipeline:

```bash
cd tools/lecture-pipeline
uv sync --all-extras
uv run pytest
```

### 5. Run the dubbing pipeline on a lecture (admin CLI)

`pnpm dub` checks whether a target lecture is ready, prints a console readiness report, and then builds its `recording.json` bundle straight into the folder `demo-api` serves recordings from (`apps/demo-api/data/recordings/<course>/<lecture>/`, the `recordings_dir` setting). You only need the course and lecture slugs: the API defaults to `QURI_API_BASE` or `http://127.0.0.1:8001`, the target languages default to `en,es,fr,ar,hi`, the source locale to `ja`, and the provider mode to `PROVIDER_MODE` or `mock`.

The Quri API must be running first. Local `demo-api` starts with `pnpm dev` only when its prerequisites are in place (`uv`, an LLM API key, and a materials index at `apps/demo-api/data/index.sqlite`); otherwise `pnpm dev` falls back to MSW mock mode, which has no API on port 8001.

Check readiness without writing anything (`--check` exits `0` when the lecture is ready and `1` when a required item is missing):

```bash
pnpm dub --course openquri-demo --lecture demo-lecture --check
```

Run the mock pipeline (no paid calls, transcripts only):

```bash
pnpm dub --course openquri-demo --lecture demo-lecture
```

Run the full dubbing pipeline (after the setup in [Dubbing pipeline](#dubbing-pipeline)):

```bash
pnpm dub --course <course> --lecture <lecture> --provider-mode gemini --target-lang en --check
pnpm dub --course <course> --lecture <lecture> --provider-mode gemini --target-lang en
```

Both `pnpm dub --course ...` and `pnpm dub -- --course ...` work. Optional overrides are passed through: `--video <path>` / `--video-url <url>`, `--vtt <path>`, `--dub-lang <locales|none>`, `--slides-pdf <path-or-url>`, `--slides-locale <locale>`, `--slides-json`, `--zoom-passcode`, `--quri-token`, `--quri-cookie`, `--fixture-dir`, `--download-video`, `--out`, `--quri-api-base`, and `--provider-mode`.

Example readiness report for a lecture that is ready:

```text
OpenQuri dub preflight: course=demo-course lecture=lecture-01
  API: http://127.0.0.1:8001   provider: mock   output: /workspace/open-quri/apps/demo-api/data/recordings/demo-course/lecture-01
------------------------------------------------------------------------
[OK]      Quri API & lecture: demo-course/lecture-01 found on http://127.0.0.1:8001.
[OK]      Video link: zoom link posted in the lecture materials: https://example.zoom.us/rec/share/synthetic-share-token
[OK]      Slide PDF: slide material 11111111-1111-4111-8111-111111111111 (ja).
[WARN]    Transcript: Mock mode: using a fixture/synthetic transcript (fine for testing).
[OK]      Provider: mock mode (no API key needed).
------------------------------------------------------------------------
Ready to run (1 warning(s)).
```

When something is missing, the report marks it `[MISSING]`, ends with `Cannot run yet (N missing item(s))`, and exits `1` without a traceback. Each missing item comes with the fix. Local `demo-api` has no admin upload page and no upload API: courses, lectures, and materials come from `apps/demo-api/data/materials/manifest.json`, and the index is rebuilt with `uv run python scripts/build_index.py --materials-dir data/materials --output data/index.sqlite` (run from `apps/demo-api`). That manifest only supports `.txt`/`.md` file materials, so it cannot hold a video link or a slide PDF; for local `demo-api`, pass the recording with `--video` / `--video-url` and the slides with `--slides-pdf`. For example, if the lecture slug does not exist:

```text
[MISSING] Lecture lookup: Lecture 'lecture-77' was not found in course 'demo-course' on http://127.0.0.1:8001.
          Lectures in course 'demo-course': lecture-01
          Available courses: demo-course (lecture-01)
          How to add a lecture in local demo-api (there is no admin upload page or upload API):
            1. Edit apps/demo-api/data/materials/manifest.json and add the course/lecture entry, e.g.
               {"slug": "demo-course", "title": "...", "lectures": [{"slug": "lecture-77", "title": "...", "materials": [{"title": "...", "file": "notes.md"}]}]}
            2. Put the referenced .txt/.md material files in apps/demo-api/data/materials/
            3. Rebuild the index (from apps/demo-api):
               uv run python scripts/build_index.py --materials-dir data/materials --output data/index.sqlite
            4. Restart demo-api (pnpm dev). See apps/demo-api/README.md, '教材索引（index.sqlite）の作り方'.
```

A missing slide PDF is only a `[WARN]`, and the pipeline still runs. When the run finishes, it prints where `recording.json` was written and the preview URL, for example `http://localhost:5173/courses/openquri-demo/lectures/demo-lecture`.

### 1. Problem & Design

![OpenQuri multilingual lecture dubbing pipeline flowchart](docs/assets/lecture-pipeline-flow.gif)

Some courses are offered only in Japanese. Quri already brings each course's materials together, including the links posted for lecture recordings on Zoom or other platforms. What is missing is the language side for those recordings. Live captioning and translation has not closed this gap: it produces word errors and unfinished sentences, the slides stay in Japanese, and there is no dubbed version that plays directly with the materials Quri already shares. So the gap for non-Japanese speakers has stayed large.

OpenQuri closes it by using the lecture link that is already posted in the course materials. It reads that recording, then dubs and indexes it inside Quri, so students get the dubbed audio, translated slides, and a synced transcript they can search, all in one 16:9 player. The posted link is the source; nothing about how Quri shares materials needs to change.

This fork adds a **locale-agnostic multilingual lecture-recording experience** inside OpenQuri's existing stack, driven directly by OpenQuri's locale master (`packages/contracts/locales/locales.json`: `ja`, `en`, `es`, `fr`, `ar` RTL, `hi`, plus any future locale):

- **In-app lecture viewer (`apps/learning-app/src/features/lecture-recording/`):**
  - A **Lecture recording** card on the lecture page opens a video and transcript view (`/courses/:courseSlug/lectures/:lectureSlug/recording`).
  - **Display language:** The recording follows Quri's own display-language setting, and keeps the playback position and play state when that setting changes.
  - **Bilingual transcript panel:** Highlights the active line via binary search, clicks to seek video and jump slides, displays a `Machine-translated` badge where applicable, provides one-click original text reveal (per line), supports cross-language search, and renders right-to-left (`dir="rtl"`) cleanly for Arabic (`ar`).
  - **Complete 6-language UI dictionary (O-3):** All 32 `recording_*` i18n keys are localized across `ja`, `en`, `es`, `fr`, `ar`, and `hi`.
- **Locale-agnostic OpenAPI contract & `demo-api` support (M-3 & O-1):**
  - Added `GET /v1/courses/{course_slug}/lectures/{lecture_slug}/recording` to `packages/contracts/openapi/root.yaml` using locale-keyed maps (`media`, `slides.documents`, `lines[].text`) so adding a new language requires zero schema changes.
  - Implemented the matching FastAPI route and static media mount in `apps/demo-api/src/presentation/rest/recordings.py`.
- **Offline multi-language dubbing & slide-sync pipeline (`tools/lecture-pipeline/`):**
  - Clean `uv` workspace package porting our production Booth lecture-dubbing pipeline: WebVTT parsing with `<= 15s` window splitting, slide-page timeline mapping, spoken-text normalization (`snake_case`/markdown cleanup for TTS), slide-grounded context translation (`PROVIDER_MODE=mock` with zero keys, or live Gemini Flash / Bedrock), Modal GPU worker config (6-GPU Cohere Transcribe 2.0 ASR with 10s scaledown, 10-GPU IndexTTS-2 voicing with 20s scaledown, `/tmp` tar staging), and validated OpenQuri `recording.json` export.

#### Benchmark: Zoom baseline vs. OpenQuri pipeline

![Benchmark: Zoom auto-transcription and translation vs. OpenQuri pipeline](docs/assets/benchmark-zoom-vs-pipeline.png)

Anonymized aggregate across two Japanese technical lectures (120 min and 115 min). No course content is included. **Session A** and **Session B** are the two recordings. The timing baseline is the earlier export, whose segment boundaries follow Zoom's cue windows. The translation baseline is Zoom's English, stored alongside those lines (repeated overlap hints removed before counting words). The pipeline column is the current export: Cohere Transcribe 2.0 with segments capped at 15 s, plus slide-grounded translation.

| Metric | Session A baseline | Session A pipeline | Session B baseline | Session B pipeline |
| --- | ---: | ---: | ---: | ---: |
| Segments longer than 15 s | 157 / 627 (25.0%) | 0 / 839 (0%) | 118 / 624 (18.9%) | 0 / 784 (0%) |
| Longest segment | 59.8 s | 15.0 s | 53.7 s | 15.0 s |
| Total segments | 627 | 839 | 624 | 784 |
| Japanese characters captured | 48,714 | 46,731 | 31,727 | 32,190 |
| Japanese characters per second of recording | 6.77 | 6.49 | 4.61 | 4.68 |
| English words | 20,067 (Zoom) | 19,687 | 13,756 (Zoom) | 13,983 |
| English lines with leftover Japanese | 0 | 0 | 0 | 0 |
| snake_case tokens in English | 0 | 4 | 0 | 0 |
| Clock-style tokens (h:mm) in English | 3 | 1 | 8 | 6 |
| Empty English lines | 0 | 0 | 0 | 0 |

Across both recordings, segments longer than 15 s drop from 275 / 1,251 (22.0%) to 0 / 1,623, and the longest segment drops from 59.8 s to 15.0 s. Japanese text volume stays about the same (80,441 vs. 78,921 characters). The earlier export of Session B has 5 segments with no Japanese text; the pipeline has none. English word counts are close (33,823 for Zoom vs. 33,670 for the pipeline). Neither side leaves Japanese in the English lines. The pipeline still has 4 snake_case tokens in Session A, so spoken-text cleanup is not fully done there. Most clock-style tokens are ordinary times such as the top of an hour, not only 24-hour clocks.

### 2. How to Start & Switch Display Language

#### Seeded demo (zero backend, zero API keys — recommended for quick evaluation)

The repo ships an original Apache-2.0 demo recording in `seed/demo-recording/` (about 2.4 MB): a 40-second synthetic lecture with Japanese source audio and dubbed tracks, slide PDFs, a timestamped transcript in all 6 locales, and `slideRegion` / `speakerBox` layout metadata.

```bash
pnpm install
pnpm seed
pnpm dev:mock
```

`pnpm dev:mock` and `pnpm dev` also seed automatically when the demo files are missing, so `pnpm seed` is only needed if you want to reset them.

1. Open `http://localhost:5173/courses/openquri-demo/lectures/demo-lecture`. The lecture's Course Material lists the slides and a posted lecture recording link (`講義録画（Zoom）`). Click **Watch recording** on the **Lecture recording (multilingual)** card.
2. **Switch display language:** Open **Settings** (bottom-left profile menu) and select `日本語`, `English`, or `Español` (also `Français`, `العربية`, `हिन्दी`). The dubbed audio, captions, translated slides, and UI change together, and playback position is kept. The speaker camera from the source video stays in the corner over the translated slide.
3. **Search the transcript:** type a word such as `language`, `idioma`, or `言語` in the transcript search to jump to the moment it is spoken.

The other mock courses still use the older synthetic 96-second RAG demo lecture.

#### Local `demo-api` mode (O-1)

`pnpm seed` also copies the demo bundle to `apps/demo-api/data/recordings/openquri-demo/demo-lecture/`, where demo-api serves it at `GET /v1/courses/openquri-demo/lectures/demo-lecture/recording`. Relative media and slide PDF paths in `recording.json` are resolved to `/static/recordings/...`. demo-api itself still needs an LLM API key and a materials index for chat, so use mock mode for a zero-key check.

Drop any `recording.json` bundle produced by `tools/lecture-pipeline` into `apps/demo-api/data/recordings/<course_slug>/<lecture_slug>/` and run `pnpm dev`:

```bash
cd tools/lecture-pipeline
uv run quri-lecture-pipeline \
  --vtt sample.vtt \
  --slides-json slides.json \
  --source-lang ja \
  --target-lang en,es,fr,ar,hi \
  --provider-mode mock \
  --out ../../apps/demo-api/data/recordings/ml-basics/nn
```

#### Auto-discover the video link (Zoom, YouTube, Vimeo, direct file) and slides from Quri (one command)

`ingest-quri` reads the lecture's materials through the standard OpenQuri student API, the same endpoints on local `demo-api` and live Quri:

- `GET /v1/courses/{course_slug}/lectures/{lecture_slug}/materials` lists the lecture materials. A `link` material whose `external_url` is a Zoom cloud recording (`zoom.us/rec/share/...`), a YouTube or Vimeo link, or a direct video file (`.mp4`, `.webm`, `.mov`, ...) becomes the recording source. Zoom is preferred when several video links exist.
- `GET /v1/materials/{material_id}` gives the slide PDF (`file_type: pdf`) and its `content_url`. The primary-source (`--source-locale`, default `ja`) PDF is downloaded into the bundle for slide alignment.
- `GET /v1/documents/{document_id}` resolves individual language versions, so `recording.slides.documents` links each locale to Quri's own slide document. If only the primary-source slides exist, just that locale is linked.

```bash
cd tools/lecture-pipeline
# Local demo-api (no auth needed)
uv run quri-lecture-pipeline ingest-quri \
  --quri-api-base http://127.0.0.1:8001 \
  --course ml-basics --lecture nn \
  --source-locale ja --target-lang en,es,fr,ar,hi \
  --provider-mode mock \
  --out ../../apps/demo-api/data/recordings/ml-basics/nn

# Live Quri: token from QURI_API_TOKEN (or --quri-token / --quri-cookie).
# With --provider-mode gemini the video is downloaded and transcribed by GPU ASR
# (Zoom passcode via --zoom-passcode or ZOOM_PASSCODE). Mock mode never contacts Zoom;
# it uses --vtt, a .vtt in --fixture-dir, or a synthetic transcript.
uv run quri-lecture-pipeline ingest-quri \
  --quri-api-base https://<live-quri-api> \
  --course <course_slug> --lecture <lecture_slug> \
  --provider-mode gemini --out ./bundle
```

Add `--discover-only` to print what was found as JSON without building a bundle (the video link is shown with its passcode redacted, plus `video_provider` and `source_type`). If the lecture has no video link, the command stops with a clear error. The existing local-file mode (`--vtt ...`) is unchanged.

You can also pass a video URL directly, without Quri, for example a public YouTube lecture plus its slides PDF (see [`tools/lecture-pipeline/README.md`](tools/lecture-pipeline/README.md)):

```bash
cd tools/lecture-pipeline
uv run quri-lecture-pipeline --vtt lecture.vtt --video "https://www.youtube.com/watch?v=<id>" --slides-pdf slides.pdf --out ./bundle
```

### Dubbing pipeline

`pnpm dub --provider-mode gemini` produces a dubbed lecture end to end:

1. **Source.** The lecture video is downloaded and its audio extracted at 48 kHz.
2. **ASR and diarization.** Cohere Transcribe 2.0 transcribes the audio on Modal GPUs with word timestamps, and pyannote labels the speakers. There is no fallback to Zoom or VTT text: if the GPU app is unavailable the preflight reports `[MISSING]`. `--vtt <path>` is an explicit opt-in that skips ASR and diarization.
3. **Segmentation.** Windows longer than 15 s are split on the ASR word timestamps, preferring sentence ends and pauses.
4. **Slide sync.** Video frames are matched to the pages of the slide PDF to build `slideTimeline`, and each transcript line gets the page shown at that time. Stretches with no matching slide stay as gaps, so the player shows the original video there. `slideRegion` and `speakerBox` are then detected from the matched pages.
5. **Translation.** Gemini Flash translates the text into any target language, using the slide text as terminology context and each line's duration as a length hint.
6. **Voice.** One clean 6–15 s reference clip per speaker is chosen automatically from the lecture. IndexTTS-2.5 on Modal (L4/A10G) clones each speaker's voice. A speaker with too little clean speech gets a stock voice.
7. **Pacing.** Lines are placed on the lecture clock at natural speed. A line may borrow the silence after it, speed-up is capped at 1.15×, and no source-language audio is mixed under the dub. Each dubbed track is exported as `dubbed-<locale>.mp4` with 48 kHz audio.
8. **Export.** `recording.json` lists only the media tracks that were actually produced, points slides at the PDFs copied into the bundle, and uses the video's real duration.

IndexTTS-2.5 can voice `zh`, `en`, `ja`, `es` and `ar`. Other targets, such as `fr` and `hi`, get translated transcripts only and are reported with `[WARN]`. Use `--dub-lang en` to voice only some targets, or `--dub-lang none` for transcripts only. If `--slides-pdf` is in another language than the lecture, pass `--slides-locale`.

Finished ASR, translation, slide sync and voice stages are cached in a `.dub-cache` folder outside the bundle (or under `QURI_DUB_CACHE`), so rerunning after a failure does not repeat them. An interrupted GPU job is resumed. Delete that folder to start over.

#### Setup

Install FFmpeg and poppler-utils (`pdftoppm`, `pdftotext`).

**Hugging Face.** Create a read token and accept the access conditions of [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1), [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0) and [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1).

**Modal.** Deploy the bundled GPU app on your own account:

```bash
cd tools/lecture-pipeline
uv run --extra gpu modal token new
export QURI_GPU_TOKEN="$(openssl rand -hex 32)"
uv run --extra gpu modal secret create quri-lecture-gpu QURI_GPU_TOKEN="$QURI_GPU_TOKEN" HF_TOKEN=<your-hf-token>
uv run --extra gpu modal deploy modal_app.py
```

Keep `QURI_GPU_TOKEN` in your environment when running `pnpm dub`. The pipeline finds the deployed `quri-lecture-gpu` app through your Modal login (`~/.modal.toml` or `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`). To use an existing compatible endpoint instead, set `QURI_GPU_ENDPOINT` to its URL and `QURI_GPU_TOKEN` to its worker key.

**Gemini.** Set `GEMINI_API_KEY` (Google AI Studio). `QURI_GEMINI_MODEL` overrides the default `gemini-2.5-flash`. For a Vertex AI fallback, set `VERTEX_SA_JSON` to a service-account key or point `GOOGLE_APPLICATION_CREDENTIALS` at one. The fallback is used when `GEMINI_API_KEY` is absent or AI Studio returns 401, 402, 403 or 429. Optional settings are `GOOGLE_CLOUD_PROJECT`, `QURI_VERTEX_LOCATION` (default `global`), `QURI_VERTEX_MODEL` (default `gemini-3-flash-preview`), and `QURI_TRANSLATE_BACKEND` (`auto`, `ai-studio` or `vertex`).

### Pipeline architecture and cost for a 2-hour lecture

1. **Find the recording.** `ingest-quri` reads the lecture materials from the Quri API and picks the posted recording link (Zoom, YouTube, Vimeo, or a direct video file), plus the slide PDF.
2. **Detect the layout.** A frame scan finds the slide area (`slideRegion`) and the speaker camera (`speakerBox`), so the player can put translated slides in the slide area and keep the speaker visible.
3. **Transcribe and split.** Cohere Transcribe 2.0 on Modal GPUs transcribes the Japanese audio, with speaker diarization. Long segments are split to 15 seconds or less so captions and slides stay in sync.
4. **Translate with the slides.** Each segment is translated with the slide text as context, which keeps technical terms consistent with the slides.
5. **Dub and align.** IndexTTS-2.5 on Modal clones the lecturer's voice for each language. The dubbed lines are placed back on the lecture timeline, and the translated slides are swapped in for the slide area.
6. **Export once, serve many languages.** The heavy steps (layout, ASR, diarization) run once per lecture. Each extra language only adds translation, dubbing, and slide export. The result is one `recording.json` bundle per lecture.

Cost for one 2-hour (120 min) lecture, from December 2026 list prices (Modal L4 about $0.80/hour, Gemini Flash for translation):

| | 1 language | 5 languages | Slides, 16:9 video, searchable transcript |
| --- | ---: | ---: | --- |
| OpenQuri pipeline | ~$1.70–$2.20 | ~$8–$10 | Yes |
| ElevenLabs Dubbing v2 / v2.5 ($2.20/min) | $264 | $1,320 | No, audio only |
| ElevenLabs Dubbing v1 ($0.50/min) | $60 | $300 | No, audio only |

For one language the OpenQuri side is about $0.12 for ASR and diarization (paid once for all languages), $0.05–$0.15 for translation, and $1.50–$2.00 for voice cloning.

### Deployment

**Docker Compose (local, Coolify, or a VPS)**

```bash
docker compose up --build
# http://localhost:8080/courses/openquri-demo/lectures/demo-lecture
```

The image builds learning-app in mock mode with the seeded demo, so it needs no API keys and no backend. `Dockerfile` uses `node:24-bookworm-slim` and `nginx:1.27-alpine`, both multi-arch, so the same compose file builds on amd64 and on arm64 (for example an Oracle Cloud Ampere VPS). On Coolify, create an app from this repo with Docker Compose as the build pack and point the domain at port 80 of the `openquri` service. Set `OPENQURI_PORT` to change the host port.

To serve the app against demo-api or a real Quri API instead, build with `VITE_API_BASE_URL=https://<api-host> docker compose up --build`.

**Environment variables**

`.env.example` lists every variable: Compose port and API URL, demo-api settings, pipeline settings (`PROVIDER_MODE`, `GEMINI_API_KEY`, `QURI_API_TOKEN`, `ZOOM_PASSCODE`), and the Modal worker settings. Copy it only if you need non-default values, and never commit a filled `.env`.

**Modal GPU worker**

The GPU settings used by the pipeline (6-GPU Cohere Transcribe 2.0 ASR with 10 s scaledown, 10-GPU IndexTTS with 20 s scaledown, `/tmp` tar staging) are in `tools/lecture-pipeline/src/quri_lecture_pipeline/modal_gpu.py`. The worker itself is the Booth GPU app, which is not vendored in this repo:

```bash
pip install modal && modal token new
modal secret create booth-modal BOOTH_MODAL_TOKEN=... HF_TOKEN=...
modal deploy modal_app/booth_gpu.py
```

`modal deploy` prints an HTTPS URL. Give that URL and the same token to the caller as `MODAL_GPU_URL` and `MODAL_TOKEN`. `HF_TOKEN` is only needed for pyannote diarization when there is no Zoom transcript. Without Modal, the pipeline still runs in `--provider-mode mock` and exports a bundle.

**Run the pipeline on a public lecture URL**

```bash
cd tools/lecture-pipeline
uv run quri-lecture-pipeline --vtt lecture.vtt --video "https://www.youtube.com/watch?v=<id>" --slides-pdf slides.pdf \
  --source-lang ja --target-lang en,es --provider-mode mock --out ./bundle
```

Or start from the link posted in Quri with `ingest-quri` (see above), then copy `bundle/` to `apps/demo-api/data/recordings/<course_slug>/<lecture_slug>/`.

### 3. Main Changes from Upstream `open-quri`

| Area | Path | Summary |
| --- | --- | --- |
| OpenAPI contract | `packages/contracts/openapi/schemas/recordings.yaml`, `root.yaml` | Added locale-agnostic `LectureRecording` schema & endpoint; regenerated TS + Python models |
| Demo API | `apps/demo-api/src/presentation/rest/recordings.py` | Serves local `recording.json` + `/static/recordings/` with path-traversal protection |
| Learning App | `apps/learning-app/src/features/lecture-recording/`, `RecordingPage.tsx`, `recording-screen.tsx` | Recording viewer with video and transcript, 6-locale switcher, RTL transcript |
| Mocks & i18n | `apps/learning-app/src/mocks/handlers/recordings.ts`, `src/i18n/locales/*.json` | 100% synthetic 6-locale Multimodal RAG demo lecture; 32 `recording_*` keys in all 6 languages |
| Pipeline CLI | `tools/lecture-pipeline/` | End-to-end dubbing: Modal ASR, diarization, slide sync, Gemini translation, cloned-voice TTS, pacing and `recording.json` export |

### 4. Points We Would Like Evaluated

- **Mergeability & code quality:** Follows OpenQuri's exact feature-folder boundaries, React 19 / ESLint rules (0 errors), TypeScript strict build, Storybook stories, Vitest unit/component tests, and Python `pytest` + `ruff` checks.
- **True locale-agnosticism:** Zero hardcoded `ja`/`en` branches in the contract, UI, or pipeline; works seamlessly across all 6 locales including Arabic RTL.
- **Zero course data (M-6):** All demo content is 100% synthetic; no Matsuo Lab course slides, recordings, transcripts, or secrets are committed.

### 5. Annual Cost Estimate at ~200,000 Participants / Year (O-5)

Because dubbed audio, translated transcripts, and slide-synced video are **generated once per lecture per target language** and cached on a CDN, AI compute cost scales with *lectures* rather than *participants*:

- **Assumptions:** 12 lectures/course × 5 courses/year = 60 lectures/year (~90 min each), dubbed into 5 non-Japanese languages (`en`, `es`, `fr`, `ar`, `hi`), serving 200,000 participants/year (~20M lecture views/year, ~250 MB average HLS/MP4 egress per completed view).
- **Per-lecture generation (1 language, 90 min):**
  - ASR (Modal L4, 6 GPUs, 10s scaledown): ~$0.12 (shared across all 5 target languages)
  - Slide-grounded translation + completeness retry (Gemini Flash / Bedrock Nova Lite): ~$0.35–$0.60
  - Voice cloning TTS (Modal L4, 10 GPUs, 20s scaledown): ~$1.50
  - **Total AI generation:** ~$2.00/lecture/language → **~$600/year** for 60 lectures × 5 languages (**$0.003/participant/year**).
- **Delivery (CDN egress):** Using Cloudflare R2 (zero egress fee) or CloudFront (~$0.02–$0.05/GB at volume), static delivery dominates total operating cost (~$0/mo on R2 + $15/mo storage, or ~$0.01/view on traditional CDN).

### 6. External Libraries & APIs Used

- **Frontend:** Existing OpenQuri workspace packages only (React 19, Vite 7, TanStack Query, Zustand, Tailwind CSS 4, shadcn/ui, `@quri/material-viewer`, MSW 2 — MIT / Apache-2.0). No extra frontend runtime dependencies were added.
- **Pipeline (`tools/lecture-pipeline`):** `httpx` (BSD-3-Clause), `pydantic` (MIT), `numpy` (BSD-3-Clause), `pillow` (MIT-CMU), `cryptography` (Apache-2.0 / BSD-3-Clause), `modal` client (Apache-2.0), FFmpeg (LGPL-2.1+ or GPL, run as a subprocess) and poppler-utils (GPL-2.0/3.0, run as a subprocess).
- **GPU models and libraries (downloaded at deploy or run time, not bundled in this repository):**

| Component | Use | License | Notes |
| --- | --- | --- | --- |
| [Cohere Transcribe 2.0](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) | ASR | Apache-2.0 | |
| [pyannote.audio](https://github.com/pyannote/pyannote-audio) | Diarization library | MIT | |
| [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1) and [segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0) | Diarization models | MIT | Gated: requires a Hugging Face account and accepting the access conditions |
| [pyannote/wespeaker-voxceleb-resnet34-LM](https://huggingface.co/pyannote/wespeaker-voxceleb-resnet34-LM) and [speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) | Diarization models | CC-BY-4.0 | Attribution required |
| [IndexTTS-2.5](https://github.com/index-tts/index-tts) (IndexTTS-2 family) | Voice cloning | bilibili Model Use License Agreement | **Restricted.** See below |
| [Silero VAD](https://github.com/snakers4/silero-vad) | Voice activity detection | MIT | |
| Transformers, Accelerate, huggingface_hub, ONNX Runtime, FastAPI | Model runtime and GPU API | Apache-2.0 / MIT | |
| [YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet) (ONNX conversion by [mydubber-org/yamnet-onnx](https://huggingface.co/mydubber-org/yamnet-onnx)) | Sound event labels for restoring original non-speech sounds (optional `sounds` extra) | Apache-2.0 | Downloaded at run time |
| PyTorch, torchaudio | Model runtime | BSD-3-Clause / BSD-2-Clause | |

- **IndexTTS license restrictions:** organizations with more than 100 million monthly active users or more than RMB 1 billion in annual revenue need a separate license from bilibili. The model and its outputs may not be used to improve other AI models except IndexTTS derivatives or non-commercial models. Downstream recipients must be bound by the same terms, and high-risk uses such as medical, military or automated decision-making are prohibited. Model outputs count as derivative works under that agreement.
- **Hosted services (your own credentials, not used in mock mode):** Google Gemini API ([Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms)) or Vertex AI ([Google Cloud terms](https://cloud.google.com/terms)), and [Modal](https://modal.com/legal/terms) for GPU compute.
- **Voice cloning:** only clone a speaker's voice with their permission.

---

# open-quri (Upstream Reference)

学習支援サービス Quri の一部を、オープンソースとして公開するリポジトリです。AI × 教育の実験的なアイディアを、誰でも手元で試せる状態にすることを目指します。

ライセンスは [Apache License 2.0](LICENSE) です。

## いま動かせるもの

1. **モックモード**: 受講者向け SPA **learning-app** を MSW のモックだけで単体起動。バックエンド・LLM の API キー・認証（Auth0）はいずれも不要
2. **RAG agent モード**: 単体で動く RAG agent（`apps/demo-api`）に learning-app を接続し、教材のローカル検索つきチャットを体験。必要なのは各自の OpenAI API キー、または Gemini API キー（Google AI Studio の無料枠でよい）のどちらか 1 つのみ

```
apps/
  learning-app/     # 受講者向け React SPA
  demo-api/         # 単体で動く RAG agent（FastAPI + sqlite ローカル検索）
  desktop/          # デスクトップアプリの試作（検証用。製品のコードではない）
packages/
  ui/                          # @quri/ui            共有 UI コンポーネント
  material-viewer/             # @quri/material-viewer 教材ビューア（PDF / ipynb）
  auth-react/                  # @quri/auth-react    ログイン（useAuth()。Auth0 / 汎用 OIDC）
  contracts/                   # @quri/contracts     受講者向け API 契約
  eslint-config/               # @quri/eslint-config ESLint の共通設定
  chat-core/                   # quri-chat-core      chat ドメイン + RAG チャットエンジン（Python）
  chat-presentation-adapters/  # quri-chat-presentation-adapters chat のイベントを SSE の形式に変換する（Python）
  primitives/                  # quri-primitives     ドメインの基本型（Python）
  ruff-config/                 # quri-ruff-config    ruff の共通設定（Python）
  ast-grep-rules/              # quri-ast-grep-rules ESLint と ruff にない自作の lint ルール（ast-grep・Python）
```

## 必要なもの

- Node.js 24（`.nvmrc` 参照）
- pnpm 10（`packageManager` でピン留め済み）
- （demo-api モードのみ）[uv](https://docs.astral.sh/uv/) 0.12.10 以降と、OpenAI API キーか Gemini API キーのどちらか

## 起動

```bash
pnpm install
pnpm dev            # http://localhost:5173
```

`pnpm dev` は demo-api の前提（uv / `LLM_PROVIDER` に対応する API キー / ANSWER_AGENT_MODEL_NAME / 教材索引）が揃っていれば **demo-api + learning-app を同時起動**し、揃っていなければ案内を表示して **MSW モックモード**で起動します。設定は demo-api 自身の設定の読み込みで確かめるので、`apps/demo-api/.env` はサーバと同じ書き方（行末コメントなど）で読まれます。モックモードを明示するには `pnpm dev:mock` を使います。

demo-api モードのセットアップ（環境変数・教材索引の作り方・教材の差し替え）は [`apps/demo-api/README.md`](apps/demo-api/README.md) を参照してください。

### Gemini（無料枠）で動かす

OpenAI のキーがなくても、Google AI Studio の無料枠の Gemini API キーだけで demo-api モードを動かせます。
`apps/demo-api/.env` に次を書き、Gemini の埋め込みで作った教材索引を `apps/demo-api/data/index.sqlite` に置いてから
`pnpm dev` を実行します。

```bash
# apps/demo-api/.env
LLM_PROVIDER=gemini
GEMINI_API_KEY=...                            # 環境変数で渡しているなら書かなくてよい
ANSWER_AGENT_MODEL_NAME=gemini-3.5-flash-lite
```

1 つの質問で Gemini を複数回呼ぶため、無料枠の 1 分あたりの上限にすぐ達します。チャットに
「AIの応答を生成できませんでした。しばらくしてからもう一度お試しください。」と出たら、1 分ほど待ってから送り直してください。
索引の作り方と、上限に達したときの詳しい対処は [`apps/demo-api/README.md` の「Gemini（無料枠）で動かす」](apps/demo-api/README.md#gemini無料枠で動かす)を参照してください。

> [!NOTE]
> 教材は同梱していません。`apps/demo-api/README.md` の手順で索引（`index.sqlite`）を生成するか、
> 配布された `index.sqlite` と教材ファイルを受け取った場合は `apps/demo-api/README.md` の
> 「配布された教材索引（index.sqlite）を使う」に従って配置してください。

`pnpm dev` で起動した demo-api は、`apps/demo-api/src` と `packages/chat-core/src` のファイルを保存すると自動で再起動します（数秒）。

## GitHub Codespaces で動かす

手元に Node.js・pnpm・uv を入れずに、ブラウザだけで demo-api と learning-app を動かせます。Codespace を作ると、`.devcontainer/` の設定で Node.js 24・pnpm 10・uv と依存が入ります。

Codespace を作ってから最初の質問を送るまで、**約 5 分** かかります（2-core のマシン、プリビルドなしで実測）。

| 区間 | 時間 |
|------|------|
| 作成から、ブラウザで VS Code が開くまで | 約 2 分 |
| 教材索引を置いて展開するまで | 約 1 分 |
| `pnpm dev` を実行してから、ブラウザで learning-app が開けるまで | 約 2 分 |

実測には `.md` 1 件の小さな教材索引を使いました。配布される索引や教材ファイルが大きいときは、アップロードの分だけ長くなります。

### 1. API キーを Codespaces のシークレットに登録する

API キーはコードやファイルに書かず、Codespaces のシークレットとして渡します。Codespace を作る **前に** 登録してください（作った後に登録したときは、Codespace の停止と再開が要ります）。

1. GitHub の [Settings → Codespaces](https://github.com/settings/codespaces) の「Secrets」で「New secret」を押す
2. 次の 2 つを登録し、それぞれ「Repository access」でこのリポジトリを選ぶ

| 名前 | 値 |
|------|-----|
| `OPENAI_API_KEY` | OpenAI API キー |
| `ANSWER_AGENT_MODEL_NAME` | 応答に使うモデル名（例: `gpt-5.6-luna`） |

リポジトリの「Code → Codespaces → … → New with options」から作る場合は、作成画面の「Recommended secrets」でも入力できます。

### 2. Codespace を作る

リポジトリの「Code → Codespaces → Create codespace on main」を押します。ブラウザに VS Code が開き、続けて依存のインストールが走ります。ターミナルにプロンプトが戻るまで待ってください。

### 3. 教材索引と教材ファイルを置く

配布された `data/` ディレクトリを、左のエクスプローラーの `apps/demo-api/` にドラッグ＆ドロップします。置き終えると次の形になります（`apps/demo-api/data/` は `.gitignore` 済みで、コミットされません）。

```
apps/demo-api/data/
├── index.sqlite
└── materials/
```

zip で配られた場合は、zip を `apps/demo-api/` にドロップしてから、ターミナルで展開します。

```bash
cd apps/demo-api && python -m zipfile -e data.zip . && cd -
```

### 4. 起動する

```bash
pnpm dev
```

`learning-app は https://<codespace 名>-5173.app.github.dev で開きます` と表示され、ブラウザの新しいタブで learning-app が開きます。開かないときは、下のパネルの「ポート」タブで 5173 の地球儀のアイコンを押します。

- ブラウザが開くのは learning-app（5173）だけです。API と教材ファイルは learning-app の dev サーバーが demo-api（8001）へ中継するので、どちらのポートも「プライベート」のままで動きます。公開に変える必要はありません
- この中継は、ブラウザで開いた Codespace で使う前提です。VS Code のデスクトップ版から Codespace につないだ場合は動きません

### 5. システムプロンプトを書き換える

システムプロンプトは `pydantic_ai_engine.py` の `_ANSWER_RULES` です。`pnpm dev` を動かしているのとは別のターミナルで、次のコマンドを実行するとエディターで開きます（ターミナルは、パネルの「＋」で増やせます）。

```bash
code packages/chat-core/src/quri_chat_core/infrastructure/pydantic_ai_engine.py
```

`_ANSWER_RULES = (` の下に、1 行ずつ `"...\n"` の形で指示が並んでいます。たとえば 1 行目の下に次の 1 行を足すと、回答の最後に確認の問題がつくようになります。

```python
_ANSWER_RULES = (
    "You are an educational assistant. Answer students' questions carefully.\n"
    "Always end your answer with one short quiz question to check the student's understanding.\n"
    ...
```

保存すると demo-api が自動で再起動し（ターミナルに `Reloading...` と出ます）、次の質問から新しいプロンプトで答えます。learning-app の再読み込みや `pnpm dev` のやり直しは要りません。

### 6. 回答までの流れ（トレース）を読む

Codespaces では `QURI_TRACE=1` にしてあり、質問を送るたびに、`pnpm dev` のターミナルに `--- trace ---` から `--- end trace ---` までのまとまりが出ます。AI が呼んだ検索のツールと返ったチャンク、AI が根拠として申告したチャンクと、アプリが引用から外したチャンクとその理由が読めます。

同じ中身は `apps/demo-api/data/traces.jsonl` に 1 回の質問につき 1 行で残ります。システムプロンプトを書き換えると `[versions]` の `prompt=` の値が変わるので、書き換えの前後の回答を見比べられます。読み方と `jq` での集計の例は [`apps/demo-api/README.md`](apps/demo-api/README.md) の「トレースを読む」を参照してください。

### うまくいかないとき

| 症状 | 対処 |
|------|------|
| `pnpm dev` が「MSW モックモードで起動します」と表示する | 表示された不足を解消して `pnpm dev` をやり直す。シークレットを Codespace を作った後に登録したときは、Codespace を停止して再開する。急ぐときは `apps/demo-api/.env` に `OPENAI_API_KEY=...` と `ANSWER_AGENT_MODEL_NAME=...` を書いてもよい（`.gitignore` 済み） |
| `Port 5173 is already in use` で止まる | 前の `pnpm dev` が残っている。そのターミナルが残っていれば Ctrl+C で止める。見つからなければ、下の「残った `pnpm dev` を止める」の手順で止めてからやり直す |
| 質問を送るとエラーになる | ターミナルの demo-api のログを見る。API キーの誤りやモデル名の誤りが多い。モデルによっては動かないことがあるので、まず `ANSWER_AGENT_MODEL_NAME` を既定の `gpt-5.6-luna` にして試す |
| 教材を開くと 404 になる | `apps/demo-api/data/materials/` のファイル名が索引と一致しているか確かめる（[`apps/demo-api/README.md`](apps/demo-api/README.md) を参照） |
| 「教材索引のスキーマバージョンが一致しません」で起動しない | このリポジトリの版に合う `index.sqlite` を配布元から取り直す |

#### 残った `pnpm dev` を止める

learning-app（5173）と demo-api（8001）で待っているプロセスを探し、その pid を止めます（`pkill -f "vite --port 5173"` では、プロセスのコマンド名が一致せず止まりません）。

```bash
ss -ltnp | grep -E ':(5173|8001) '
# LISTEN ... 127.0.0.1:5173 ... users:(("node",pid=1234,fd=23))
kill 1234   # 表示された pid に置き換える
```

## 動作確認用のサンプル教材（モックモード）

MSW モックモードで教材ビューア（PDF / Jupyter Notebook）を手元で確認するには、**任意の** PDF / ipynb を以下の名前で配置してください。モックハンドラがこれらを教材の中身として参照します。

| 配置先 | 用途 |
|--------|------|
| `apps/learning-app/public/sample_portrait.pdf` | 縦向きの PDF 教材 |
| `apps/learning-app/public/sample_landscape.pdf` | 横向きの PDF 教材（講義スライド等） |
| `apps/learning-app/public/sample_notebook.ipynb` | 演習ノートブック |

権利保護のためサンプル教材はリポジトリに同梱していません。これらのパスは `.gitignore` で除外済みなので、配置したファイルがコミットされることはありません。未配置の場合は教材ビューアがファイルを読み込めず 404 になりますが、それ以外の機能は問題なく動作します。

## テスト / Lint

```bash
pnpm test           # 各ワークスペースの単体テスト
pnpm lint           # TypeScript の各パッケージの ESLint
pnpm format         # Prettier
```

Python のパッケージ（`packages/` と `apps/` の下で `pyproject.toml` を持つもの）は、ルートの `pyproject.toml` で 1 つの [uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/) にまとめ、外部の依存の版を ルートの `uv.lock` 1 つで固定しています。テストと lint は、パッケージのディレクトリで流します。

```bash
cd packages/chat-core
uv sync --all-extras   # このパッケージとそれが使う依存だけを、ルートの .venv に入れる
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

- `.venv` はルートの 1 つを共有します。別のパッケージのディレクトリで `uv sync` すると、そのパッケージの依存に入れ替わります。すべてのパッケージの依存を入れるには、ルートで `uv sync --all-packages --all-extras` を流します
- 依存を足したり上げたりしたら、`uv lock` でルートの `uv.lock` を更新します。パッケージ間の依存は `tool.uv.sources` の `workspace = true` で指します

ESLint と ruff にない自作のルール（Python の複数行コメントの禁止など）は、PR で追加した行だけを検査します。使い方は [`packages/ast-grep-rules/README.md`](packages/ast-grep-rules/README.md) を参照してください。

## 貢献・脆弱性の報告

- 現在、メンテナー以外からの Pull Request は受け付けていません。提案やバグ報告は Issue で受け付けています。詳しくは [CONTRIBUTING.md](CONTRIBUTING.md) を参照してください。
- 脆弱性は公開の Issue には書かず、[SECURITY.md](SECURITY.md) の手順で非公開で報告してください。

## 開発上の注意

- このリポジトリは一般公開されています。**秘密情報（API キー・トークン・本番のホスト名やバケット名など）は一切コミットしないでください。**
- API 契約は受講者向けの必要最小限のみを公開します。非公開エンドポイントの形状を持ち込まないでください。
- 何を誰から守り、何は守らないかは [脅威モデル](docs/threat-model.md) を参照してください。対策を足すときや、脆弱性の指摘を判断するときの前提です。
- 教材のドキュメント（多言語教材）の契約の意味は [多言語教材の公開契約](docs/multilingual-materials-contract.md) を参照してください。
- Claude Code / Codex の共通設定を変更する場合は、[AI agent 設定の SSOT](docs/agent-configuration.md)を参照してください。

## ライセンス

[Apache License 2.0](LICENSE) で公開しています。著作権表示は [NOTICE](NOTICE) を参照してください。
