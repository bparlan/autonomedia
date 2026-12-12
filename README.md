# Autonomedia | Compose-Only Social Publishing Runtime

_Independent Open-Source Project · 2026 – present_

An agent-assisted runtime that prepares platform-specific drafts, opens the
platform composer in a persistent local browser profile, types the draft at
human speed, and stops. Submission stays a human keystroke.

---

### Proven Capabilities

- Composes drafts in persistent local Chromium profiles (`mastodon`, `linkedin`,
  `x`) using accessibility-first selectors and human-paced typing.
- Keeps the operator in the loop: ideas are created, approved per platform, and
  only then picked up by the scheduler.
- Contains **no publish code path**: no submit selector is located, no click on
  a publish control exists, and nothing is submitted on the operator's behalf.
- Runs entirely on a local SQLite file, with no queue service, broker, or SaaS
  dependency.
- Uses **AEF/SDD** (Agent Execution Framework / Spec-Driven Development) as the
  engineering framework for the project's growing complexity.

> **Why AEF/SDD?**
> AEF/SDD became necessary because Autonomedia reached a level of architectural complexity—browser automation, persistent sessions, multi-platform adapters, scheduling windows, and AI-assisted content—that exceeded the capacity of ad-hoc workflows.

---

> [!WARNING] Under Active Development
> Autonomedia is an experimental, local-first runtime. APIs, schemas, browser selectors, and platform adapters are evolving. Use it with supervision.

---

## Architecture

Autonomedia is a single-process Python runtime: a synchronous SQLite store, an
asyncio scheduler loop, isolated Playwright-backed platform handlers, and a
FastAPI server that serves one operator dashboard plus a small JSON API.

```text
+----------------------------+        +-----------------------------+
|  Dashboard (FastAPI + JS)  | ---->  |  SQLite store (façade)      |
|  left rail: version, roster|        |  ideas, contents,           |
|  health, contents matrix   |        |  connections, post_history  |
+----------------------------+        +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  Scheduler (asyncio loop)   |
                                      |  verified + green only      |
                                      +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  Platform handlers          |
                                      |  Playwright, per-platform   |
                                      |  persistent browser profile |
                                      |  compose() only             |
                                      +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  Platform composer          |
                                      |  draft typed, never sent    |
                                      +-----------------------------+
```

### Idea Lifecycle

Statuses come from `src/autonomedia/core/status.py` and are the only allowed
literals:

1. **`pending_rewrite`** — the default for a newly created idea.
2. **`ready_to_post`** — set as soon as at least one platform is verified by an
   operator (`POST /api/ideas/{id}/approve` or `just approve`); clearing every
   verification returns the idea to `pending_rewrite`.
3. **`failed`** — reserved for a terminal error recorded by the store. The
   compose path never sets it: composing publishes nothing, so a failed
   composition always leaves the idea where it was.

`posted`, `published`, `approved`, `rewriting`, and `prepared` remain in the
vocabulary for a future publish recorder, but no runtime code path writes them
today. Composition deliberately leaves the idea status unchanged.

### Core Layers

- **Store (`src/autonomedia/core/database.py`)** — synchronous SQLite façade:
  `store_idea`, `get_idea(s)`, `approve_idea`, `save_content` / `latest_content`,
  `upsert_connection` / `list_connections`, `record_post`, `get_post_history`.
  `AUTONOMEDIA_DB_PATH` selects the file. Drafts live in `contents` (one row per
  idea, platform and spec id); connection state in `connections` plus each
  profile's `session.json`.
- **Scheduler (`src/autonomedia/scheduler.py`)** — `process_ready_ideas` loops
  every 60 seconds and calls `process_idea`: for each verified platform with a
  green connection it resolves the newest draft (rendering one on first use) and
  calls `handler.compose()`, then records the attempt in `post_history`. It never
  changes idea status and never submits.
- **Session plane (`src/autonomedia/browser/`)** — `connect` opens the platform
  in the operator's own profile and waits for the human; `revoke` wipes it.
  `connection_status()` derives `green` / `expired` / `uninitialized` / `unknown`
  from `session.json` and the profile dir, with no browser launch and no request.
- **Platforms (`src/autonomedia/platforms/`)** — per-platform handlers behind
  `src/autonomedia/core/platform/`: `compose(content, options)` opens the
  platform composer, types the draft (45–140 ms per key, 150–600 ms between
  words), and returns `{"status": "composed"}`. `validate_auth()` is offline and
  reports only local profile evidence.
- **Manual CLI (`src/autonomedia/run_manual.py`)** — the `create` / `approve` /
  `compose` subcommands used by the `just` recipes; it delegates to the same
  `scheduler.compose_platform` for explicitly named platforms.
- **Operator CLI (`src/autonomedia/cli/main.py`)** — `init-db`, `scheduler`,
  `connect <platform>`, `revoke <platform>` (packaged as `autonomedia-ideas`).
- **Web (`src/autonomedia/web/`)** — FastAPI app serving the dashboard at `/`
  and JSON under `/api`: `health`, `ideas`, `preview`, `connections`, `contents`.
- **Logging (`src/autonomedia/core/logging.py`)** — stdlib logging configuration
  used by the runtime.

---

## Installation

### Prerequisites

- **OS**: macOS or Linux
- **Python**: 3.12 or higher
- **Package Manager**: `uv` (required exclusively; do not use bare `pip`,
  `poetry`, or `python`)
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
| Platform URL | platform default | `MASTODON_URL`, `LINKEDIN_URL`, `X_URL` |

There are no tokens to configure. Login state lives in the persistent browser
profile that `just connect <platform>` creates and `just revoke <platform>`
wipes; the runtime never reads, logs, or transmits cookies.

---

## Usage

All recipes live in `justfile`; every command runs through `uv`.

```bash
just init-db                    # create the SQLite schema
just create-idea "Topic" "Base content" "mastodon"
just approve <idea-id> mastodon # verify one platform for this idea
just connect mastodon           # headed browser, operator logs in; writes session.json
just revoke mastodon            # delete the profile, back to uninitialized
just compose-one-shot <idea-id> mastodon # type the draft into the composer, once
just run-scheduler              # poll every 60s and compose ready ideas
just serve                      # http://localhost:8000
```

Packaged entry points mirror these: `autonomedia-ideas`, `autonomedia-scheduler`,
`autonomedia-serve`.

### Dashboard and API

- `GET /` — the operator dashboard: a fixed 240 px rail (version, connection
  roster, `db`/`runtime`/`tests`/`src` indicators) next to Ideas, Contents,
  Platforms and Scheduler views.
- `POST /api/ideas` — create an idea; returns `201` with the idea id.
- `GET /api/ideas?status=<status>` — filter the backlog.
- `GET /api/ideas/{id}/posts` — recorded compose attempts.
- `POST /api/ideas/{id}/approve` — approve a platform (body: `{"platform": "..."}`).
- `POST /api/ideas/{id}/preview` — dry-run draft preview; it does not compose.
- `GET /api/connections` — per-platform session status derived from `session.json`.
- `GET /api/contents[?idea_id=]` — the draft matrix; `PUT /api/contents/{idea}/{platform}`
  stores an edit as a new spec row.
- `GET /api/health` — `{version, increment, db, runtime, tests, src}`; a failing
  section degrades to `unknown` and never returns 500.

### Tests

```bash
uv run python -m pytest -q                      # unit + AI suites
uv run python -m pytest tests/integration -q
uv run python -m pytest tests/e2e/use_cases -q  # needs Chromium
just check                                      # ruff + mypy
```

---

## Design Decisions

### Compose-Only by Construction

The highest-risk action available is typing text into a composer. Handlers do
not implement `post()`; `PlatformHandler.ensure_profile()` refuses to launch a
browser when the persistent profile directory is missing or empty, and the
platform source tree contains zero `.click(` calls. Publishing is a human
decision made in the browser the runtime opened.

### Local-First Runtime

User data and browser session cookies stay on the machine. There is no hosted
aggregator, no credential forwarding, and the whole pipeline is inspectable with
`sqlite3`.

### Browser-First (Playwright) over Fragile APIs

Platform APIs are frequently paywalled, restricted, or deprecated. Autonomedia
drives persistent Chromium profiles with accessibility-first selectors
(`get_by_role`, `get_by_label`) so adapters survive UI redesigns.

### One Status Vocabulary

`src/autonomedia/core/status.py` is the single source of truth. Neither modules
nor SQL string literals may diverge from it; the store binds statuses as
parameters.

### One Version Number

`autonomedia.__version__` is the only version in the tree. `pyproject.toml`
resolves it dynamically, `/api/health` reports it, and `docs/CHANGELOG.md`
starts with a heading that must match it.

### Spec-Driven Development (SDD) via AEF

Changes ship as increments with an explicit allowlist, a test gate, and a
documented verification. `just check` is the local contract;
`.github/workflows/ci.yml` runs the same lint, typecheck, unit, and integration
jobs.

---

## Contributing

1. **Use `uv` exclusively** — `uv run <cmd>`, never bare `python`/`pytest`.
2. **Verify before claiming done** — `uv run python -m py_compile <file>` after a
   Python edit, then the narrowest test that covers the change.
3. **No debug prints** — use the stdlib logging setup in
   `src/autonomedia/core/logging.py`.
4. **Preserve platform isolation** — no shared profiles, cookies, or selectors
   between platforms.
5. **Respect the increment allowlist** — run `just graph-scope-check` on the
   declared directories.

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

### 2. Composing the Draft

```bash
just compose-one-shot 6f2c1d9e-... mastodon
```

A headed Chromium window opens with the operator's saved profile, the Mastodon
composer receives the draft word by word, and the process exits. The window
stays open for the operator to review and submit. No `post_history` row is
written and the idea status is unchanged.

### 3. Repeated Composition Is Safe

Re-running the compose command on the same idea opens the composer again and
types the draft again. Because nothing is submitted, repeating is harmless; the
operator decides when the draft has been sent.

---

## Where things are

| Path | Holds |
|---|---|
| `src/autonomedia/` | store, scheduler, session plane, platform handlers, FastAPI app, CLIs |
| `frontend/` | the rail UI (`public/index.html`, `static/app.js`); no build step |
| `docs/SPEC.md` | the current functional contract |
| `docs/WORKFLOW.md` | increments, gates, closure, archival policy |
| `docs/PLAYBOOK.md` | operator procedures, verification, failure modes |
| `docs/archive/M18-closure.md` | what M18 changed, with evidence per invariant |
| `plans/autonomedia-mvp-plan-v2.md` | frozen INC-01..INC-17 record |
| `_archive/` | frozen history (pre-M18 code, docs, tests); never imported |

Version `0.11.0`. Everything outside `_archive/` describes the shipped runtime;
`_archive/` describes the retired publishing system and must not be read as
current behaviour.
