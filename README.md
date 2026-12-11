<p align="center">
  <img src="docs/assets/banner.svg" alt="AniMind: type a topic, get a narrated, animated explainer video" width="100%">
</p>

<p align="center">
  <b>Type a topic. Get a narrated, animated explainer video.</b><br>
  A team of AI agents writes the script, plans every scene, animates it with Manim,
  records a voiceover and checks its own work before it hands you an MP4.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#workflows">Workflows</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#docker">Docker</a> ·
  <a href="#troubleshooting">Troubleshooting</a>
</p>

---

## Demo

<p align="center">
  <img src="docs/assets/demo.gif" alt="Highlights from a generated video about compound interest" width="640">
</p>

Highlights from a video AniMind made for *"Explain compound interest with $100 at 10% per year"*.
Watch the full two-minute video, with voiceover:
**[docs/assets/demo-compound-interest.mp4](docs/assets/demo-compound-interest.mp4)**.

Every video opens with Mochi the cat and the topic, ends with a thank-you note, and carries
a small translucent Mochi in the bottom-right corner.

## What it does

- **Plans like a studio.** A researcher, writer and director turn your topic into a storyboard:
  narration for each scene plus a concrete picture to draw. A producer reviews it and sends it
  back for changes if it isn't clear or can't be animated.
- **Draws the maths.** Calculations get a picture (bars, coins, number lines, areas) with the
  equations appearing beside it as the narration reaches them.
- **Picks the right tool per scene.** The Smart workflow uses a ready-made diagram kit when one
  fits and draws freely when none does.
- **Checks its own work.** Math checks, a layout check for overlapping or off-screen text, render
  retries, and a vision model that looks at still frames and asks for fixes.
- **Lets you edit.** Change any scene's narration or picture description and regenerate just that
  scene; the final video is stitched again.
- **Runs on free APIs.** Works with Groq or any OpenAI-compatible gateway, with automatic failover
  between providers. Voiceover runs locally with Kokoro.

## Quick start

### 1. Prerequisites

| Tool | Version | Why |
|---|---|---|
| Python | 3.13+ | backend |
| [uv](https://docs.astral.sh/uv/) | latest | Python package manager |
| Node.js | 20+ (22 recommended) | frontend |
| ffmpeg | any recent | audio/video merging and stitching |
| LaTeX | TeX Live | equations in Manim |
| Cairo and Pango | dev headers | Manim rendering |

On Ubuntu or Debian:

```bash
sudo apt install ffmpeg pkg-config libcairo2-dev libpango1.0-dev \
  texlive-latex-extra texlive-fonts-recommended dvisvgm
```

On macOS: `brew install ffmpeg cairo pango pkg-config` and [MacTeX](https://www.tug.org/mactex/)
(or BasicTeX).

You also need **one LLM API key**: a free [Groq](https://console.groq.com/keys) key is enough to
start.

### 2. Backend

```bash
cd backend
uv sync                                   # install Python dependencies
uv run python scripts/install_kokoro.py   # download the local voice model (about 300 MB)
cp .env.example .env                      # then add your API key to .env
uv run uvicorn app.main:app --port 8000 --reload
```

Check it's up: `curl http://localhost:8000/api/health` returns `{"ok":true}`.

### 3. Frontend

```bash
cd frontend
npm install
npm run dev                               # http://localhost:3000
```

The frontend talks to `http://localhost:8000` by default. To point it somewhere else, set
`NEXT_PUBLIC_BACKEND_URL` before `npm run dev` or `npm run build`.

> **Note:** in this repository `frontend/` is a git submodule pointer. If the folder is empty
> after cloning, the frontend code lives in its own repository; clone it into `frontend/`.

### 4. Make a video

1. Open **http://localhost:3000** and type a topic, for example
   *"Explain compound interest with $100 at 10% per year"*.
2. Review the storyboard. Edit any scene's narration or picture if you like.
3. Pick a workflow (**Smart** is a good default) and press **Produce all scenes**.
4. Watch each scene's progress live. A video takes about 5 to 15 minutes on free APIs.
5. Play or download the final MP4. Regenerate any single scene if you want it redone.

## How it works

```mermaid
flowchart LR
    T[Topic] --> R[Researcher] --> W[Writer] --> D[Director]
    D --> P{Producer review}
    P -- revise --> D
    P -- approved --> S[Storyboard]
    S --> E[For each scene]
    E --> V[Voiceover] --> K{Kit or<br>free drawing?}
    K -- kit --> KC[Kit spec] --> C[Math and layout checks]
    K -- custom --> FC[Free drawing] --> C
    C -- defects --> FX[Repair] --> C
    C -- ok --> RN[Render with Manim] --> M[Merge audio] --> Q{Vision QA}
    Q -- fix --> FX
    Q -- pass --> A[Scene ready]
    A --> ST[Stitch with intro, ending and watermark] --> F[final_video.mp4]
```

**Studio stage (once per project).** The researcher gathers facts, the writer drafts the script,
and the director turns it into scenes, each with narration and a precise visual description.
Calculation scenes also get *equation shots*: the steps to show beside the picture.

**Scene stage (for each scene).**

1. **Voiceover.** Kokoro reads the narration locally. If speech fails, the scene is muted and
   gets burned-in subtitles instead.
2. **Spec.** The coder writes a declarative scene spec (objects, layout regions, timed beats),
   either through a diagram kit or as free drawing. A deterministic compiler turns the spec into
   Manim code, enforcing frame bounds, layout and timing.
3. **Checks and repair.** A math check verifies the numbers; a layout probe renders the scene's
   geometry and finds overlapping, off-screen or unreadable text; a repair agent fixes the spec.
   Each loop has a retry limit.
4. **Render and merge.** Manim renders the scene; ffmpeg merges the voiceover, speeds up long
   animations slightly (at most 1.25x) and holds the last frame so nothing is cut off.
5. **Vision QA.** A vision model looks at frames taken at still moments (not mid-transition) and
   either accepts the scene or asks for specific fixes.
6. **Fallbacks.** If a kit can't draw a scene, it is drawn freely. Only if that also fails does
   the scene fall back to a simple bullet-point layout.

**Stitch.** Scenes are joined with the mascot intro and thank-you ending, and the watermark is
added to the explanation scenes.

## Workflows

Each pipeline is a graph of nodes stored as JSON. You can open, copy and edit them in the
**Studios** page of the app; the backend validates every graph (connected branches, bounded loops)
before running it.

| Workflow | Best for | How it draws |
|---|---|---|
| **Smart** | most topics | picks a diagram kit per scene, free drawing when none fits |
| **Default** | general explainers | free drawing from a declarative spec |
| **Kits** | structured topics (algorithms, charts) | diagram kits only |
| **Quality v2** | maximum polish | spec with layout and vision repair loops |
| **Direct code** | experiments | the model writes raw Manim code |

The built-in graphs live in `backend/app/workflow/builtin/` and
`backend/app/workflow/default_workflow.json`.

## Configuration

All settings live in `backend/.env` (start from `backend/.env.example`). Every variable starts
with `ANIMIND_`.

### Language models

**Option A: Groq (simplest).**

```env
ANIMIND_GROQ_API_KEY=your_groq_key
ANIMIND_GROQ_API_KEY_BACKUP=optional_second_key   # used when the first hits its limits
```

**Option B: any OpenAI-compatible gateway, with failover.** Providers are tried in order when one
runs out of quota:

```env
ANIMIND_LLM_PROVIDER=openai
ANIMIND_LLM_BASE_URL=https://your-gateway.example/v1
ANIMIND_LLM_API_KEY=your_key
ANIMIND_LLM_MAX_CONCURRENCY=2
ANIMIND_LLM_FALLBACKS=[{"name":"backup","base_url":"https://other-gateway.example/v1","api_key":"...","model":"model-name","vision_model":"optional-vision-model"}]
```

Model choices can be overridden with `ANIMIND_PLANNER_MODEL`, `ANIMIND_CODER_MODEL`,
`ANIMIND_FIXER_MODEL` and `ANIMIND_FALLBACK_MODEL`.

### Other settings

| Variable | Default | What it does |
|---|---|---|
| `ANIMIND_TTS_PROVIDER` | `kokoro` | `kokoro` (local, CPU) or `groq` |
| `ANIMIND_TTS_VOICE` | `af_heart` | Kokoro voice |
| `ANIMIND_VISION_CRITIQUE` | `true` | turn vision QA on or off |
| `ANIMIND_ROUTER_API_KEY` | empty | optional separate vision QA provider |
| `ANIMIND_BRANDING` | `true` | mascot intro, thank-you ending and watermark |
| `ANIMIND_MEDIA_DIR` | `media` | where videos and intermediate files go |
| `ANIMIND_DATABASE_URL` | `animind.db` | SQLite database file |
| `ANIMIND_CORS_ORIGINS` | `["http://localhost:3000"]` | frontend origins allowed to call the API |

Retry limits and scene counts are set per workflow node in the Studios editor, not in `.env`.

> **Keep your keys secret.** `backend/.env` is gitignored; never commit it.

## Docker

The backend image includes Manim, LaTeX, ffmpeg and the Kokoro voice model.

```bash
docker build -t animind backend
docker run -d --name animind-backend \
  --env-file backend/.env \
  -p 127.0.0.1:8000:8000 \
  -v animind-data:/data \
  animind
```

The `animind-data` volume keeps the SQLite database and rendered media. Run the frontend as in
[Quick start](#3-frontend), or build it with
`NEXT_PUBLIC_BACKEND_URL=https://your-api npm run build && npm start`.

**Deploying publicly:** the API has no login, and every video spends your LLM credits. Put it
behind a password (for example basic auth on the reverse proxy) or a private network. Use a
server with at least 4 vCPU and 8 GB RAM; rendering and voiceover run on the CPU and the app
produces one video at a time. If you use nginx, turn off response buffering for
`/api/projects/*/events` so live progress streams.

## The mascot

Mochi the cat lives in `backend/assets/mascot/`:

- `cat.svg`: drawn only with filled shapes, so Manim can load it with
  `SVGMobject("assets/mascot/cat.svg")` inside explanation scenes.
- `cat.png`: the watermark image.

The intro and ending are rendered once with Manim and cached
(`media/<project>/branding/` and `media/_branding/`). Set `ANIMIND_BRANDING=false` to turn
branding off.

## Development

```bash
cd backend
uv run pytest -q                       # full test suite (about 3 minutes)
uv run pytest -q tests/test_branding.py
```

**Benchmark workflows through the running app.** Each topic and workflow becomes a normal project,
produced one at a time and scored:

```bash
cd backend
PYTHONPATH=. uv run python scripts/bench_app.py --topics scripts/topics_smoke.txt --out media/bench \
  --workflows "Smart,Default"
```

Results land in `media/bench/<workflow>/eval.csv`.

### Repository map

```
backend/
├── app/
│   ├── main.py            API routes (projects, scenes, videos, live events)
│   ├── api/               workflow and benchmark-results routes
│   ├── services/          storyboard and production services, job manager
│   ├── workflow/          workflow engine: nodes/, builtin/ graphs, validator, compiler, runner
│   ├── agents/            LLM clients and provider failover, studio and scene graphs, TTS
│   ├── prompts/           writer, director, producer, coder, repair and QA prompts
│   ├── pipeline/          spec compiler, kits, layout checks, renderer, video, branding
│   └── db/                SQLAlchemy models, repositories, Alembic migrations
├── assets/                icons and the mascot
├── scripts/               Kokoro installer, benchmark runner, cleanup tools
└── tests/                 pytest suite
frontend/                  Next.js app (topic page, project editor and player, studios, results)
docs/                      results write-ups and README assets
research/                  papers the design draws on
```

More background: [HOW_IT_WORKS.md](HOW_IT_WORKS.md), [DOCUMENTATION.md](DOCUMENTATION.md),
[PLAN.md](PLAN.md), [QUALITY_NOTES.md](QUALITY_NOTES.md).

## Troubleshooting

| Problem | Fix |
|---|---|
| `LaTeX error` or `dvisvgm not found` while rendering | install the TeX Live packages listed in [Prerequisites](#1-prerequisites) |
| `pycairo` or `manimpango` fails to build during `uv sync` | install `libcairo2-dev`, `libpango1.0-dev` and `pkg-config` |
| Scenes are silent with subtitles | the voiceover failed: run `uv run python scripts/install_kokoro.py`, or set `ANIMIND_TTS_PROVIDER=groq` |
| `429` or quota errors | free tiers have daily limits: add a backup key or `ANIMIND_LLM_FALLBACKS`, or wait for the reset |
| Frontend shows network errors | check the backend is on port 8000, `NEXT_PUBLIC_BACKEND_URL`, and `ANIMIND_CORS_ORIGINS` |
| A new production stopped an earlier one | the app makes one video at a time; a new request replaces the running one |
| Disk filling up | with the backend idle, `uv run python scripts/cleanup_media.py` lists unreferenced media; add `--apply` to delete it |
