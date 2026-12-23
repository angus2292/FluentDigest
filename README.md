# Summary practice

A web app for practising spoken summarising in English. You read a short
article, then, with the article hidden, record a spoken summary and answer three
questions that are read aloud to you. The app transcribes your answers, scores
them and gives advice. A dashboard shows your history and scores over time.

![One practice session, from choosing a topic to reading the feedback](docs/images/walkthrough.gif)

## How it works

| 1. Read | 2. Speak from memory | 3. Get feedback |
|---|---|---|
| ![The reading screen with a short article](docs/images/reading.png) | ![The answering screen, recording the second question](docs/images/answering.png) | ![The feedback screen with scores and a model summary](docs/images/feedback.png) |
| Pick a topic and difficulty. Claude finds a recent story and writes a short article at your level. Read it until you can retell it. | The article is hidden. Record a summary, then answer three questions that are spoken, not shown. Record again as often as you like. | Each answer is transcribed and scored on accuracy, coverage, concision, own words and, for questions, completeness, with advice, grammar notes and a model answer. Play your recording next to its transcript. |

**What it does**

- **Fresh articles at three levels.** Ten topics, easy to hard, written from
  real stories found by web search, with proper names kept to a minimum.
- **Listening, not reading, for questions.** Questions are read aloud at slow,
  normal or fast speed: detail, inference and opinion.
- **Speech-to-text that keeps your mistakes.** It transcribes what you actually
  said, slips included, so grammar advice has something to correct. It can run
  in the cloud or locally on a Mac with Qwen3-ASR.
- **Progress over time.** The dashboard tracks your overall score and each
  skill across sessions.
- **Light and dark themes**, following your system setting or the toggle.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img alt="The dashboard: start a new session, see score trends and average score by skill" src="docs/images/dashboard.png">
</picture>

The pictures were taken in fake-provider mode (see below), so the article,
transcript and scores are canned samples rather than real feedback.

## Quick start

There are two ways to run it. Both start in fake-provider mode, which uses
canned articles, transcripts and scores, so the app works before you have any
API keys.

### On your own machine

Requires [uv](https://docs.astral.sh/uv/) and Node.js.

```sh
./run.sh
```

Open http://localhost:5173. Data is stored in SQLite under `backend/data/`.

### As services with Docker

Requires Docker with Compose.

```sh
cp .env.example .env      # then edit .env, at least POSTGRES_PASSWORD
docker compose up -d --build
```

Open http://localhost:8080. This starts three services:

| Service | What it does |
|---|---|
| `db` | Postgres 17, storing sessions, articles and scores |
| `backend` | The API, which applies database migrations when it starts |
| `web` | nginx serving the front-end and passing `/api` to the backend |

`./app.sh` runs all of this plus the local speech-to-text server (see below) with
one command:

```sh
./app.sh start       # STT server (if LOCAL_STT=1), then docker compose up -d --build
./app.sh stop        # docker compose down, then stop the STT server; data is kept
./app.sh status      # what is running
./app.sh logs stt    # follow the STT server log; or logs backend, web, db
```

Other useful commands:

```sh
docker compose logs -f backend    # watch the API
docker compose up -d --build      # rebuild after changing code or .env
docker compose down               # stop; data is kept
docker compose down -v            # stop and delete all data
```

## Settings (`.env`)

Copy `.env.example` to `.env` in the project root and edit it. `./run.sh` does
the copy for you on first run. Both ways of running read the same file, and you
must restart after changing it.

| Setting | Default | Meaning |
|---|---|---|
| `FAKE_PROVIDERS` | `1` | `1` uses canned data and needs no keys. `0` uses the real services below. |
| `ANTHROPIC_API_KEY` | empty | Key for Claude, which finds and writes the articles and scores your answers. Required when `FAKE_PROVIDERS=0`. |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Claude model to use. `claude-sonnet-5-5` is cheaper. |
| `STT_API_KEY` | empty | Key for the speech-to-text service. Required when `FAKE_PROVIDERS=0`. |
| `STT_BASE_URL` | `https://api.openai.com/v1` | Any service with an OpenAI-compatible `/audio/transcriptions` endpoint. |
| `STT_MODEL` | `gpt-4o-mini-transcribe` | Transcription model on that service. This one keeps the speaker's own wording, slips included, which grammar advice depends on; `whisper-1` tends to tidy grammar. Use `backend/scripts/compare_stt.py` to measure this on your own recordings. |
| `LOCAL_STT` | `0` | `./app.sh` only. `1` starts the local Qwen3-ASR server on this Mac before Docker. |
| `LOCAL_STT_PORT` | `8790` | `./app.sh` only. Port of the local speech-to-text server. |
| `ARTICLE_POOL_SIZE` | `5` | Ready articles kept prepared in the background; `0` turns the pool off. Only used when `FAKE_PROVIDERS=0`. |
| `DATABASE_URL` | SQLite file | `./run.sh` only. Set to a `postgresql+psycopg://…` URL to use Postgres. Compose ignores it and always uses its own `db` service. |
| `POSTGRES_PASSWORD` | `oral` | Compose only. Password for the bundled Postgres. Set it before the first start; Postgres reads it only when its data volume is first created. |
| `WEB_PORT` | `8080` | Compose only. Port the app is served on. |

### Switching to the real services

1. Get an Anthropic API key from https://console.anthropic.com.
2. Get a key for a speech-to-text service. The defaults are set for OpenAI.
3. In `.env` set:

   ```sh
   FAKE_PROVIDERS=0
   ANTHROPIC_API_KEY=sk-ant-...
   STT_API_KEY=sk-...
   ```

4. Restart (`./run.sh`, or `docker compose up -d`).

With real services, articles come from web search, which is the costliest step.
Each search finds three different stories in a category: one becomes an article
straight away and the other two are stored, so the next two articles in that
category are written without searching again. Stored stories expire after 30
days. Searching and writing take a while. The background pool prepares medium-level articles in advance, so
"Surprise me" at medium difficulty starts at once when the pool has an article
ready; other choices are generated on demand. Every session costs API credit.

Keep `.env` out of version control; it is already in `.gitignore`.

### Local speech-to-text on a Mac (Qwen3-ASR)

On an Apple Silicon Mac, speech can be transcribed on the machine itself with
[Qwen3-ASR](https://github.com/moona3k/mlx-qwen3-asr), at no cost per minute. It
runs on the Mac rather than in Docker, because containers cannot use the Apple GPU.
The 1.7B model needs about 3.4 GB of memory; 16 GB of RAM is plenty.

1. `brew install ffmpeg` (the server needs it to read browser recordings).
2. In `.env` set:

   ```sh
   LOCAL_STT=1
   STT_API_KEY=any-long-random-string    # shared by the app and the local server
   STT_BASE_URL=http://host.docker.internal:8790/v1
   STT_MODEL=Qwen/Qwen3-ASR-1.7B
   ```

   With `./run.sh` instead of Docker, use `STT_BASE_URL=http://127.0.0.1:8790/v1`
   and start the server with `./app.sh start` first (it is harmless that Docker also starts).
3. `./app.sh start`. The first start installs the server into `stt/.venv` and
   downloads the model, which takes a few minutes. The server only listens on
   this Mac (127.0.0.1).

### Comparing speech-to-text services

Speech-to-text can quietly drop words or tidy up what was said, which makes
answers look better or worse than they were. To measure it on real answers:

1. `./app.sh export-recordings stt/samples` copies saved recordings out of Docker.
2. Pick 10 to 15, put them directly in `stt/samples/`, and next to each write a
   `.txt` of exactly what was said, including "um", repeats and mistakes. Mark each
   mistake with asterisks, as in `the article *talk* about` or `the *the* researchers`.
3. Put `OPENAI_API_KEY` in `.env` to include OpenAI, start the local server, and run:

   ```sh
   cd backend && uv run python -m scripts.compare_stt ../stt/samples --details
   ```

It runs each service with the app's verbatim prompt and with none (add others with
`--prompt-variant "name=text"`) and reports the word error rate, the **deletion
rate** (spoken words missing from the transcript), how many fillers were kept, and
**slips kept**: how many marked mistakes came through unchanged. A service that
tidies grammar keeps fewer, and grammar advice can only correct what is in the
transcript. The feedback screen plays each recording next to its transcript, so a
learner can hear what was missed. A recording that comes out much
shorter than its length suggests is also flagged in the app, so the learner can
record it again.

## Before offering it to other people

The Compose setup runs the app as services, but the app itself is still built
for one person. Know these limits first:

- **No accounts.** Everyone who opens the site shares one history and can delete
  it. Do not expose it to people you do not trust.
- **No usage limits.** Anyone who can reach the site can start sessions that
  spend your API credit.
- **HTTPS is required for the microphone.** Browsers allow recording only on
  `localhost` or over HTTPS. To use it from another device, put a
  TLS-terminating proxy such as Caddy in front of the `web` service.
- **Recordings are stored** in the `recordings` volume and never expire.

## Usage and cost

With the real services on, every call is recorded in the `usage_record` table and
written to the backend log: Claude's input and output tokens and web searches, and
the seconds of audio sent for transcription, each with an estimated cost.

```sh
curl http://localhost:8080/api/usage        # totals per kind of call, and the last 50 calls
docker compose logs backend | grep usage    # one line per call
```

The kinds are `research` (web search for an article), `write` (writing the article,
questions and answer key), `evaluate` (scoring a session) and `transcribe`
(speech-to-text). Calls made for an attempt that was thrown away are recorded too.

Costs are estimates from the list prices in `backend/app/usage.py`; update them
there when prices change. Your providers' invoices are the real figures. A model
with no listed price is recorded with tokens but no cost.

## Database

- `./run.sh` uses SQLite by default; Compose uses Postgres. The code and the
  migrations are the same for both.
- Migrations run automatically when the backend starts.
- Existing SQLite history is not copied into Postgres. The two are separate
  stores.

## Layout

- `backend/` — FastAPI app.
  - `app/providers/` — the external services: `fake.py`, `claude.py`, `stt.py`.
  - `app/names.py` — finds proper names, to limit them in articles and hint them to speech-to-text.
  - `scripts/compare_stt.py` — measures speech-to-text services on your recordings.
  - `app/routers/sessions.py` — the API.
  - `app/pool.py` — the background article pool.
  - `alembic/` — database migrations.
- `frontend/` — React, Vite and TypeScript. One file per screen in `src/screens/`.
- `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`,
  `frontend/nginx.conf` — the Docker setup.

## Develop

```sh
cd backend && uv run pytest && uv run ruff check .
cd frontend && npm run build && npm run lint
```

After changing the API, regenerate the front-end types:

```sh
cd backend && uv run python -m scripts.export_openapi
cd frontend && npm run gen:api
```

After changing the database models, create a migration:

```sh
cd backend && uv run alembic revision --autogenerate -m "describe the change"
```
