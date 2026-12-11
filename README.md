# Autonomedia | Autonomous Social Media Infrastructure

_Independent Open-Source Project · 2026 – present_

Building an agent-assisted infrastructure for maintaining an autonomous digital presence while preserving platform-specific constraints and human authorship.

---

### Proven Capabilities

- Prepares and publishes social media content from local, persistent browser profiles using accessibility-first interaction and human-like pacing.
- Keeps the operator in the loop: ideas are created, approved per platform, and only then picked up by the scheduler.
- Records every publish attempt in `post_history`, with per-platform verification state and the resulting post URL.
- Runs entirely on a local SQLite file, with no queue service, broker, or SaaS dependency.
- Uses **AEF/SDD** (Agent Execution Framework / Spec-Driven Development) as the engineering framework for the project's growing complexity.

> **Why AEF/SDD?**
> AEF/SDD became necessary because Autonomedia reached a level of architectural complexity—browser automation, persistent sessions, multi-platform adapters, scheduling windows, and AI-assisted content—that exceeded the capacity of ad-hoc workflows.

---

> [!WARNING] Under Active Development
> Autonomedia is an experimental, local-first runtime. APIs, schemas, browser selectors, and platform adapters are evolving. Use it with supervision.

---

## Architecture

Autonomedia is a single-process Python runtime: a synchronous SQLite store, an asyncio scheduler loop, isolated Playwright-backed platform handlers, and a FastAPI server that serves one operator dashboard plus a small JSON API.

```text
+----------------------------+        +-----------------------------+
|  Dashboard (FastAPI + JS)  | ---->  |  SQLite store (façade)      |
|  create / approve / post   |        |  ideas, platforms,          |
+----------------------------+        |  post_history, posting_logs |
                                      +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  Scheduler (asyncio loop)   |
                                      |  platform pause + cooldown  |
                                      |  attempt accounting         |
                                      +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  Platform handlers          |
                                      |  Playwright, per-platform   |
                                      |  browser profile + token    |
                                      +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  post_history               |
                                      |  status + published_url     |
                                      +-----------------------------+
```

### Idea Lifecycle

Statuses come from `src/autonomedia/core/status.py` and are the only allowed literals:

1. **`pending_rewrite`** — the default for a newly created idea.
2. **`ready_to_post`** — set as soon as at least one platform is verified by an operator (`POST /api/ideas/{id}/approve` or `just approve`); clearing every verification returns the idea to `pending_rewrite`.
3. **`posted`** — a post attempt reported success; the post URL is stored in `post_history`.
4. **`published`** — terminal success status.
5. **`failed`** — the attempt budget (`MAX_ATTEMPTS`) is exhausted. The idea then stays out of the scheduler's selection and surfaces for operator triage.

`approved`, `rewriting`, and `prepared` exist in the vocabulary for the rewrite pipeline, but the shipped scheduler posts `base_content` directly once a platform is verified.

### Core Layers

- **Store (`src/autonomedia/core/database.py`)** — synchronous SQLite façade: `store_idea`, `get_idea(s)`, `approve_idea`, `record_post`, `mark_posted`, `get_post_history`, platform pause/health helpers. `AUTONOMEDIA_DB_PATH` selects the file; `get_ready_ideas` performs the scheduler's eligibility query.
- **Scheduler (`src/autonomedia/scheduler.py`)** — `process_ready_ideas` loops every 60 seconds and calls `process_idea`: per verified platform it honors platform pause, rolling cooldown, and exponential retry backoff, delegates to a platform handler, then records the outcome.
- **Platforms (`src/autonomedia/platforms/`)** — per-platform handlers and browser routines behind `src/autonomedia/browser/`; each platform owns its own profile and optional `_AUTH_TOKEN`.
- **Manual CLI (`src/autonomedia/run_manual.py`)** — the `create` / `approve` / `post` subcommands used by the `just` recipes; it can generate rewrites and post once, bypassing the scheduler.
- **Operator CLI (`src/autonomedia/cli/main.py`)** — `init-db`, `scheduler`, `login`, `post-idea` (packaged as `autonomedia-ideas`).
- **Web (`src/autonomedia/web/`)** — FastAPI app serving the dashboard at `/`, JSON under `/api`, and `/api/health`.
- **Logging (`src/autonomedia/core/logging.py`)** — stdlib logging configuration used by the runtime.

---

## Installation

### Prerequisites

- **OS**: macOS or Linux
- **Python**: 3.12 or higher
- **Package Manager**: `uv` (required exclusively; do not use bare `pip`, `poetry`, or `python`)
- **Browser**: Chromium (managed via Playwright)

### Setup

```bash
uv sync
uv run playwright install chromium
cp .env.example .env   # optional; every setting has a local default
```

### Configuration

| Setting | Default | Override |
|---|---|---|
| Database file | `runtime/autonomedia.db` | `AUTONOMEDIA_DB_PATH` |
| Profile root | `runtime/browser_profiles` | `BROWSER_DATA_DIR` |
| Platform profile | `<root>/<platform>` | `<PLATFORM>_BROWSER_DATA_DIR` |
| Platform token | none | `<PLATFORM>_AUTH_TOKEN` |
| Rewrite model | none | `GEMINI_API_KEY` |

---

## Usage

All recipes live in `justfile`; every command runs through `uv`.

```bash
just init-db                    # create the SQLite schema
just create-idea "Topic" "Base content" "mastodon"
just approve <idea-id> mastodon # verify one platform for this idea
just login mastodon             # headed browser, saves runtime/browser_profiles/mastodon
just post-one-shot <idea-id> mastodon   # bypass the scheduler, post once
just run-scheduler              # poll every 60s until interrupted
just serve                      # http://localhost:8000
```

Packaged entry points mirror these: `autonomedia-ideas`, `autonomedia-scheduler`, `autonomedia-serve`.

### Dashboard and API

- `GET /` — the operator dashboard (create, list, approve, inspect posts).
- `POST /api/ideas` — create an idea; returns `201` with the idea id.
- `GET /api/ideas?status=<status>` — filter the backlog.
- `GET /api/ideas/{id}/posts` — post history for one idea.
- `POST /api/ideas/{id}/approve` — approve a platform (body: `{"platform": "..."}`).
- `POST /api/post/{id}` — dry-run rewrite preview for one idea; it does not publish.
- `GET /api/health` — process and database health.

### Tests

```bash
uv run python -m pytest -q                 # unit + AI suites
uv run python -m pytest tests/integration -q
uv run python -m pytest tests/e2e/use_cases -q   # needs Chromium
just check                                 # ruff + mypy
```

---

## Design Decisions

### Local-First Runtime

User data, credentials, and browser session cookies stay on the machine. There is no hosted aggregator, no credential forwarding, and the whole pipeline is inspectable with `sqlite3`.

### Browser-First (Playwright) over Fragile APIs

Platform APIs are frequently paywalled, restricted, or deprecated. Autonomedia drives persistent Chromium profiles with accessibility-first selectors (`get_by_role`, `get_by_label`) so adapters survive UI redesigns.

### One Status Vocabulary

`src/autonomedia/core/status.py` is the single source of truth. Neither modules nor SQL string literals may diverge from it; the store binds statuses as parameters.

### Explicit Attempt Accounting

A post attempt is one `post_history` row. Success closes the idea for that platform; failures increment attempts and eventually mark the idea `failed` instead of retrying forever. Cooldowns are computed from `post_history.last_posted_at`, so restarts do not reset the clock.

### Spec-Driven Development (SDD) via AEF

Changes ship as increments with an explicit allowlist, a test gate, and a documented verification. `just check` is the local contract; `.github/workflows/ci.yml` runs the same lint, typecheck, unit, and integration jobs.

---

## Contributing

1. **Use `uv` exclusively** — `uv run <cmd>`, never bare `python`/`pytest`.
2. **Verify before claiming done** — `uv run python -m py_compile <file>` after a Python edit, then the narrowest test that covers the change.
3. **No debug prints** — use the stdlib logging setup in `src/autonomedia/core/logging.py`.
4. **Preserve platform isolation** — no shared profiles, cookies, or selectors between platforms.
5. **Respect the increment allowlist** — run `just graph-scope-check` on the declared directories.

---

## Examples

### 1. Creating and Approving an Idea

```bash
just create-idea "Boring automation" "Boring automation wins because it is inspectable." "mastodon,linkedin"
just approve 6f2c1d9e-... mastodon
```

Equivalent API call:

```bash
curl -s -X POST http://localhost:8000/api/ideas \
  -H 'content-type: application/json' \
  -d '{"topic":"Boring automation","content":"Boring automation wins because it is inspectable.","platforms":["mastodon"]}'
```

### 2. Stored Post History

```text
idea_id   platform   status   published_url
6f2c1d9e  mastodon   posted   https://mastodon.social/@siyah/116619458015935093
```

Each row also carries `execution_duration`, `last_posted_at`, and any `error_log`, and is what the rolling cooldown and the attempt limit read.

### 3. Terminal Failure

```text
idea_id   platform   status   error_log
6f2c1d9e  linkedin   failed   no handler for platform 'linkedin'
```

The idea stays visible for triage instead of being retried in a loop.
