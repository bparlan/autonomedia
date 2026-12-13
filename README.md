# Autonomedia | Local-First Social Publishing Runtime

_Independent Open-Source Project · 2026 – present_

An agent-assisted runtime that prepares platform-specific drafts, opens the
platform composer in a persistent local browser profile, types the draft at
human speed, and either stops or sends it when the operator explicitly asks.
Publishing is off by default, targets one platform (Mastodon), and requires a
verified session plus an approved stored draft.

---

### Proven Capabilities

- Composes drafts in persistent local Chromium profiles (`mastodon`, `linkedin`,
  `x`) using accessibility-first selectors and human-paced typing.
- Writes each platform draft once through the local FreeLLMAPI gateway, then
  stores it: the preview, the composer and the publish path all read the same
  row. `AUTONOMEDIA_LLM=off` renders the idea verbatim instead.
- Imports an exported idea CSV and generates every missing platform draft up
  front (`autonomedia-ideas import` / `generate`); each stored draft is approved,
  paused or resumed on its own before the scheduler sees it.
- Keeps the operator in the loop: ideas are created, approved per platform, and
  only then picked up by the scheduler. `Composer check` on the Contents page
  types a stored draft into the live post box and shows the read-back beside the
  draft plus a screenshot — a dry run that never clicks publish.
- Publishes only on an explicit operator action: `Publish now` on an approved,
  previewed draft, with `PUBLISH_ENABLED=true`, one platform at a time. Exactly
  one control is clicked; the result is proven by a permalink or timeline entry
  and stored with a screenshot. Anything ambiguous parks the idea as
  `needs_review` and is never retried automatically.
- Keeps the scheduler and every platform handler compose-only: nothing posts on
  a timer.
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
                                      |  draft typed by scheduler   |
                                      |  or by Publish now          |
                                      +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  publish/ (operator only)   |
                                      |  one click, then verify     |
                                      +-----------------------------+
```

### Idea Lifecycle

Statuses come from `src/autonomedia/core/status.py` and are the only allowed
literals:

1. **`pending_rewrite`** — the default for a newly created idea.
2. **`ready_to_post`** — set as soon as at least one platform is verified by an
   operator (`POST /api/ideas/{id}/approve` or `just approve`); clearing every
   verification returns the idea to `pending_rewrite`. Approval also sets
   `approved_at`, the publish gate. Editing an already-stored draft returns the
   idea to `pending_rewrite` and clears `approved_at`: the operator approved
   different text.
3. **`publishing`** — an atomic claim held only while one publish attempt runs.
   A second request cannot claim the same idea.
4. **`published`** — the click was observed on the platform and a permalink or
   timeline entry proved it. The attempt stores the URL, observed text and a
   screenshot.
5. **`needs_review`** — the click happened but the result could not be proven,
   or the composer read-back did not match. Never retried automatically.
6. **`needs_auth`** — the profile is not green, or the composer was missing.
   Run `just connect mastodon`.
7. **`failed`** — reserved for terminal compose-store errors. Compose attempts
   alone set it through `record_post`; publishing never touches that counter.

### Core Layers

- **Store (`src/autonomedia/core/database.py`)** — synchronous SQLite façade:
  `store_idea`, `get_idea(s)`, `approve_idea`, `save_content` / `latest_content`,
  `upsert_connection` / `list_connections`, `record_post`, `get_post_history`,
  plus the publish helpers `claim_idea_for_publish`, `start_publish_attempt`,
  `finish_publish_attempt`, `release_claim`. `AUTONOMEDIA_DB_PATH` selects the
  file. Drafts live in `contents` (one row per idea, platform and spec id);
  connection state in `connections` plus each profile's `session.json`.
- **Scheduler (`src/autonomedia/scheduler.py`)** — `process_ready_ideas` loops
  every 60 seconds and calls `process_idea`: for each verified platform with a
  green connection it resolves the newest draft (rewriting and storing one on
  first use), calls `handler.compose()`, then records the attempt in
  `post_history`. It never changes idea status and never submits.
- **Publish path (`src/autonomedia/publish/`)** — one operator-triggered run:
  `check_publish_ready` gates, `claim_idea_for_publish` takes the idea atomically,
  `start_publish_attempt` writes the attempt, the platform handler types the
  stored draft, `click_publish()` clicks exactly one control, then the run reads
  a permalink or the timeline entry, screenshots, and closes the attempt as
  `published`, `needs_review` or `needs_auth`. There is no retry loop.
- **Session plane (`src/autonomedia/browser/`)** — `connect` opens the platform
  in the operator's own profile and waits for the human; `revoke` wipes the
  recorded profile. Six platforms are connectable (`mastodon`, `linkedin`, `x`,
  `threads`, `bluesky`, `facebook_pages`); only the first three also have a
  handler, so only they can be composed into. Mastodon proves the login on the
  server's authenticated entry point, Bluesky by the signed-in shell it renders,
  and the rest by the cookie each site sets for a signed-in account. `connection_status()` derives `green` / `expired` /
  `uninitialized` / `unknown` from `session.json` and the profile dir, with no
  browser launch and no request. A real liveness check is explicit:
  `just health` (or `GET /api/connections/health`) launches each connected
  profile headless, four at a time, and reads one authenticated-only endpoint
  with that profile's own cookies — `live`, `needs refresh` or `unknown`, with
  no typing, no clicking and no state change. The dashboard's Platforms page
  drives all three actions against the same functions.
- **Platforms (`src/autonomedia/platforms/`)** — per-platform handlers behind
  `src/autonomedia/core/platform/`: `compose(content, options)` opens the
  platform composer, types the draft (45–140 ms per key, 150–600 ms between
  words), and returns `{"status": "composed"}`. `validate_auth()` is offline and
  reports only local profile evidence.
- **Manual CLI (`src/autonomedia/run_manual.py`)** — the `create` / `approve` /
  `compose` subcommands used by the `just` recipes; it delegates to the same
  `scheduler.compose_platform` for explicitly named platforms.
- **Operator CLI (`src/autonomedia/cli/main.py`)** — `init-db`, `scheduler`,
  `connect <platform>`, `revoke <platform>`, `health [platform ...]` (packaged
  as `autonomedia-ideas`).
- **Web (`src/autonomedia/web/`)** — FastAPI app serving the dashboard at `/`
  and JSON under `/api`: `health`, `ideas` (including `publish`), `preview`,
  `compose` (dry-run typing plus its evidence screenshot), `connections` (list,
  connect, refresh, remove), `contents`.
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
| Publish kill switch | `false` (off) | `PUBLISH_ENABLED=true` |
| Minimum publish spacing | `30` seconds | `PUBLISH_MIN_INTERVAL_SECONDS` |

There are no tokens to configure. Login state lives in the persistent browser
profile created by a connect — the dashboard's Platforms page or
`just connect <platform>` — and wiped by Remove or `just revoke <platform>`;
the runtime never reads, logs, or transmits cookies.

---

## Usage

All recipes live in `justfile`; every command runs through `uv`.

```bash
just init-db                    # create the SQLite schema
just create-idea "Topic" "Base content" "mastodon"
just approve <idea-id> mastodon # verify one platform for this idea
just connect mastodon           # headed browser, operator logs in; writes session.json
just revoke mastodon            # delete the profile, back to uninitialized
just health                     # read-only: are the connected sessions still accepted?
uv run autonomedia-ideas import export.csv --batch 2026-12-13   # load the backlog
uv run autonomedia-ideas generate                              # fill missing drafts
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
- `POST /api/ideas/{id}/approve` — approve a platform and set `approved_at`
  (body: `{"platform": "...", "verified": true}`). Editing an already-stored
  draft afterwards clears approval; approve again before publishing.
- `POST /api/ideas/{id}/preview` — dry-run draft preview; it does not compose.
- `POST /api/ideas/{id}/publish` — publish one approved draft (body:
  `{"platform": "mastodon"}`) -> `202 {"status": "publishing"}`. `409` when
  publishing is disabled, the idea is unapproved, not ready, already claimed, or
  has no draft; `404` for an unknown idea; `429` inside the minimum interval.
- `GET /api/ideas/{id}/posts` — recorded compose and publish attempts.
- `GET /api/connections` — per-platform session status derived from `session.json`.
- `GET /api/connections/health` — read-only liveness probe: launches each
  connected profile headless and reads an authenticated-only endpoint with its
  cookies; `live`, `needs refresh` or `unknown` per platform.
- `GET /api/contents[?idea_id=]` — the draft matrix; `PUT /api/contents/{idea}/{platform}`
  stores an edit as a new spec row and revokes earlier approvals for that pair.
- `POST /api/contents/{content_id}/approve|pause|resume` — approve one stored
  draft, pause it, or clear the pause; `409` when pausing an unapproved row.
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

### Scheduler and Handlers Stay Compose-Only

The scheduler and every `PlatformHandler` only compose. Handlers do not
implement `post()`; `PlatformHandler.ensure_profile()` refuses to launch a
browser when the persistent profile directory is missing or empty. A timer can
type a draft, never send it.

### Publish Is Explicit and Bounded

Publishing exists as one separate module and one endpoint. `publish.py` is the
only file in `src/autonomedia/` containing `.click(`, and it clicks exactly once
per attempt. The contract:

- **Off by default.** `PUBLISH_ENABLED=false` refuses with `409` and launches no
  browser.
- **One platform.** Only `mastodon` is publishable in 0.12.0; LinkedIn and X
  remain compose-only. Unknown platforms are refused before any browser starts.
- **Approved draft only.** `approved_at` and `ready_to_post` are both required;
  the typed body is the newest stored `contents` row, verbatim.
- **Single flight.** An atomic `UPDATE ... WHERE status='ready_to_post' AND
  approved_at IS NOT NULL` moves the idea to `publishing`; a second request
  gets `409` instead of a second post.
- **Attempt before the click.** The `post_history` row is written before the
  browser launches, and the partial unique index rejects a second `published`
  row for the same idea/platform.
- **Prove it or park it.** A permalink on the page, or a matching timeline
  entry, closes the attempt as `published`; anything ambiguous becomes
  `needs_review` with a screenshot and is never retried automatically.
- **No retry budget.** Publish never increments `attempt_count` or
  `MAX_ATTEMPTS`; the database lock covers the claim only.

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
stays open for the operator to review and submit. A `composed` row is recorded in
`post_history` with the draft id and screenshots; the idea status is unchanged.

### 3. Publishing One Approved Draft

```bash
# .env: PUBLISH_ENABLED=true
curl -s -X POST http://localhost:8000/api/ideas/6f2c1d9e-.../publish \
  -H 'content-type: application/json' \
  -d '{"platform":"mastodon"}'
# -> 202 {"status":"publishing","idea_id":"...","platform":"mastodon"}
```

Or press `publish mastodon` on the idea in the dashboard. The response is
immediate; the run happens in the background. Poll `GET /api/ideas/{id}` or the
attempt row via `GET /api/ideas/{id}/posts`:

- `published` — permalink stored in `published_url`, observed text and
  screenshot in `post_history`.
- `needs_review` — the click was made but the result could not be proven.
  Inspect the screenshot, then decide manually.
- `needs_auth` — the profile is not green; run `just connect mastodon`.

### 4. Repeated Composition Is Safe

Re-running the compose command on the same idea opens the composer again and
types the draft again. Because nothing is submitted, repeating is harmless; the
operator decides when the draft has been sent.

### 5. Repeated Publishing Is Refused

Once an idea is `published`, it no longer satisfies the claim predicate, so a
second publish request returns `409`. The partial unique index is the second
line of defence if a bug ever bypasses the status gate.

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
| `src/autonomedia/publish/` | the one operator-triggered publish path |
| `plans/autonomedia-mvp-plan-v3.md` | M19/M20/M21 plan of record |
| `_archive/` | frozen history (pre-M18 code, docs, tests); never imported |

Version `0.12.0`. Everything outside `_archive/` describes the shipped runtime;
`_archive/` describes the retired publishing system and must not be read as
current behaviour.
