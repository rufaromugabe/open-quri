# open-quri — Multilingual Lecture Recordings & Slide-Synced Dubbing

## Final Assignment Work

**Project Brief:** PJTg01 — Multilingual Learning Experience on Quri (Matsuo-Iwasawa Lab, AIE 2026)  
**Primary Theme:** Theme 2 — Materials and lecture recordings in your language (with Theme 1 alignment: machine-translation indicators, one-click original comparison, and full RTL support)  
**Author:** Rufaro Mugabe (`@rufaromugabe`)

### 1. Problem & Design

![OpenQuri multilingual lecture dubbing pipeline flowchart](docs/assets/lecture-pipeline-flow.gif)

In Quri today, global participants can read translated PDF slides one language at a time, while Zoom lecture recordings open outside Quri with ungrounded machine captions. Long Japanese utterances frequently drift out of sync with slides, technical terms break across machine translation, and switching between one's own language and the original Japanese requires leaving the app.

This fork adds a **locale-agnostic multilingual lecture-recording experience** inside OpenQuri's existing stack, driven directly by OpenQuri's locale master (`packages/contracts/locales/locales.json`: `ja`, `en`, `es`, `fr`, `ar` RTL, `hi`, plus any future locale):

- **In-app split-screen lecture viewer (`apps/learning-app/src/features/lecture-recording/`):**
  - A **Lecture recording** card on the lecture page opens a full-screen resizable split view (`/courses/:courseSlug/lectures/:lectureSlug/recording`).
  - **Unified language switcher:** Lists all available locales with native labels from `locales.json`, defaults via Quri's fallback chain (`display_locale -> en -> sourceLocale`), preserves `currentTime` and play state across language switches, and includes a one-click button to compare with `sourceLocale`.
  - **Bilingual transcript panel:** Highlights the active line via binary search, clicks to seek video and jump slides, displays a `Machine-translated` badge where applicable, provides one-click original text reveal (inline or per-line), supports cross-language search, and renders right-to-left (`dir="rtl"`) cleanly for Arabic (`ar`).
  - **Slide-synced PDF pane:** Wraps `@quri/material-viewer`'s `PdfViewer` (`goToPage`), auto-follows playback via `slideTimeline`, supports switching slide languages independently, and adds a **Side-by-side** comparison mode (selected language + original `sourceLocale`).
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

#### Mock mode (zero backend, zero API keys — recommended for quick evaluation)

```bash
pnpm install
pnpm dev:mock
```

1. Open `http://localhost:5173`, navigate to any course and lecture, and click **Watch recording** on the **Lecture recording (multilingual)** card.
2. **Switch display language:** Open **Settings** (bottom-left profile menu) and select any of the 6 supported languages (`日本語`, `English`, `Español`, `Français`, `العربية`, `हिन्दी`). The UI, transcript default language, captions, and RTL layout update immediately.
3. *(Optional)* To generate synthetic local demo MP4 videos into gitignored `apps/learning-app/public/demo-recording/` (requires `ffmpeg`, zero API keys):

```bash
node apps/learning-app/scripts/generate-demo-recording.mjs
```

*(Even without generating local MP4s, the player provides an interactive timeline scrubber so transcript sync, language switching, RTL captions, and slide navigation work immediately.)*

#### Local `demo-api` mode (O-1)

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
# With --provider-mode gemini the Zoom share link is resolved to MP4 + transcript
# (passcode via --zoom-passcode or ZOOM_PASSCODE). Mock mode never contacts Zoom;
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

### 3. Main Changes from Upstream `open-quri`

| Area | Path | Summary |
| --- | --- | --- |
| OpenAPI contract | `packages/contracts/openapi/schemas/recordings.yaml`, `root.yaml` | Added locale-agnostic `LectureRecording` schema & endpoint; regenerated TS + Python models |
| Demo API | `apps/demo-api/src/presentation/rest/recordings.py` | Serves local `recording.json` + `/static/recordings/` with path-traversal protection |
| Learning App | `apps/learning-app/src/features/lecture-recording/`, `RecordingPage.tsx`, `recording-screen.tsx` | Full-screen split recording viewer, 6-locale switcher, RTL transcript, side-by-side slides |
| Mocks & i18n | `apps/learning-app/src/mocks/handlers/recordings.ts`, `src/i18n/locales/*.json` | 100% synthetic 6-locale Multimodal RAG demo lecture; 32 `recording_*` keys in all 6 languages |
| Pipeline CLI | `tools/lecture-pipeline/` | Multi-language VTT `<= 15s` splitter, slide mapper, speech cleaner, `recording.json` exporter |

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
- **Pipeline (`tools/lecture-pipeline`):** `httpx` (BSD-3-Clause), `pydantic` (MIT), optional `modal` (Apache-2.0), optional `ffmpeg` (LGPL/GPL subprocess) and `poppler`/`pdftoppm` (GPL subprocess).
- **Optional live AI APIs (BYOK via env vars, never required in mock mode):** Google Gemini API / Amazon Bedrock (Nova Micro/Lite) for slide-grounded translation; Modal GPU (Cohere Transcribe 2.0, IndexTTS-2) for ASR & voice cloning.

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
