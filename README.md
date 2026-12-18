# Darkwire

**Stay on the wire, stay off the grind.**

A quiet, local-first wire that surfaces what matters and keeps your channels
alive on every platform.

_Independent Open-Source Project · 2026 – present_ · formerly Autonomedia; the
Python package, commands (`autonomedia`, `autonomedia-ideas`) and
`AUTONOMEDIA_*` settings keep their names for now.

An agent-assisted runtime that prepares platform-specific drafts, keeps them in
a local library, and publishes an approved draft only when the operator asks.
The scheduler selects one approved content at a time under local pacing rules;
publishing stays off unless `PUBLISH_ENABLED=true`.

---

### Proven Capabilities

- Imports an exported idea CSV (`autonomedia-ideas import`) and generates every
  missing platform draft up front (`autonomedia-ideas generate`). Rows keep their
  exported identity, platform sets are derived, and reruns change nothing.
- Keeps one brand ledger: `{{brand:key}}` in an idea body resolves to the audited
  handle for the target platform before rendering. A known brand without a
  platform handle renders its stored baseline hashtag (derived from the display
  name until edited); an unknown key renders `⟨unresolved:key⟩`, shows a warning,
  and blocks publishing. A handle edit never rewrites history, and an explicit
  re-render appends a new unapproved draft.
- Stores one draft per (idea, platform, spec). The preview, the composer and the
  publish path all read the same `contents` row; `AUTONOMEDIA_LLM=off` renders
  the idea verbatim with the `template` provider.
- Approves, pauses or resumes a draft on its own (`POST
  /api/contents/{content_id}/approve|pause|resume`). Editing a draft appends a
  new spec row and revokes every earlier approval for that idea/platform.
- Schedules approved content, not ideas: per-content backoff, daily platform
  caps, platform and global gaps, and a 72-hour link window. `schedule_view()`
  explains every blocked row; one tick selects at most one due row.
- Publishes only on an explicit operator action or a live scheduler tick with
  `PUBLISH_ENABLED=true`. Exactly one control is clicked; the result is proven
  by a permalink or timeline entry and stored with a screenshot. Anything
  ambiguous parks the content, sets a halt flag, and is never retried
  automatically.
- Keeps the operator in the loop: the rail shows the queue, blocking reasons,
  the halt banner, and per-platform connections. `Composer check` types a stored
  draft into the live post box and shows the read-back beside the draft plus a
  screenshot — a dry run that never clicks publish.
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
|  rail: version, roster,    |        |  ideas, contents, brands,   |
|  halt banner, queue        |        |  connections, post_history  |
+----------------------------+        +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  Scheduler (asyncio loop)   |
                                      |  approved + paced + green   |
                                      |  one selected content/tick  |
                                      +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  publish/ (operator or      |
                                      |  live scheduler tick)       |
                                      |  one click, then verify     |
                                      +--------------+--------------+
                                                     |
                                      +--------------v--------------+
                                      |  Platform handlers          |
                                      |  Playwright, per-platform   |
                                      |  persistent browser profile |
                                      |  compose + publish variants |
                                      +-----------------------------+
```

### Idea and Content Lifecycle

Drafts are the schedulable unit. An idea can hold six drafts, each with its own
approval, pause and repeat history.

1. **Idea captured** — `pending_rewrite` by default; `platforms` lists the
   target set. Import creates ideas in the same shape.
2. **Draft generated** — one `contents` row per idea/platform. Generation is
   idempotent: an existing row is never replaced. Explicit `{{brand:key}}` tokens
   resolve to the target platform's handle first, then the renderer enforces each
   platform's limits and appends disclosure, link, hashtags and mentions. A
   handle forgotten from the ledger renders the brand's stored baseline hashtag
   instead of a guessed username.
3. **Draft approved** — `POST /api/contents/{content_id}/approve`. Approval names
   exactly one spec; approving a second spec for the same idea/platform does not
   revoke the first. Editing appends a new spec and clears the earlier approvals
   for that idea/platform; the operator always approves the text that will be
   typed. In the Ideas table, the row's **Approve latest drafts** action approves
   the newest draft on every targeted platform after a confirmation that names
   skipped edited rows. A platform mark toggles that platform's target, removing
   the pair's approval while keeping its stored drafts.
4. **Scheduled** — the scheduler builds a view from approved contents. A row is
   eligible only when its session is green, its repeat interval has elapsed, no
   platform cap or gap is hit, the same link is outside the 72-hour window, and
   no idea/content/platform pause applies. Selection is most-overdue first.
5. **Attempting** — a live tick or an explicit publish claims the content row
   atomically and writes an `attempting` history row before launching a browser.
6. **Published** — the click was observed and a permalink or timeline entry
   proved it. The attempt stores the URL, observed text and a screenshot.
7. **Needs review / auth** — the click happened but the result could not be
   proven, or the profile was signed out. That platform is halted (the others
   keep publishing); nothing is retried automatically. Clear the cause, then
   clear its halt in the banner or with `clear-halt --platform <name>`.

Idea statuses remain in `src/autonomedia/core/status.py` for compatibility, but
publish no longer writes `publishing`/`published` on the idea. The rail derives
approval, next-due and last-URL state from `contents` and `post_history`.

### Core Layers

- **Store (`src/autonomedia/core/database.py`)** — synchronous SQLite façade:
  `store_idea`, `get_idea(s)`, `save_content` / `latest_content`,
  `approve_content` / `pause_content` / `resume_content`, `schedule_snapshot`,
  `claim_content_for_publish`, `finish_publish_attempt`, brand and handle CRUD,
  `upsert_connection` / `list_connections`, `get_post_history`.
  `AUTONOMEDIA_DB_PATH` selects the file. Drafts live in `contents` (one row per
  idea, platform and spec id); brand identity and per-platform handles live in
  `brands` and `brand_handles`; connection state in `connections` plus each
  profile's `session.json`.
- **Draft generation (`src/autonomedia/content/`)** — `generate.py` fills missing
  rows; `brands.py` resolves explicit brand tokens and reports unresolved ones;
  `render.py` is the only formatter; `drafts.py` resolves stored rows and appends
  re-rendered variants. `ai/freellmapi` writes model drafts once, and the
  template provider is the deterministic fallback. The legacy mention registry
  is promoted once by `scripts/db/import_mention_registry.py`; free-text handle
  auto-detection is gone.
- **Scheduler (`src/autonomedia/scheduler.py`)** — builds `schedule_view()`,
  selects the most overdue eligible row, and runs one tick at a time.
  `SCHEDULER_MODE=off|dry|live`; `dry` only logs the selection, `live` requires
  `PUBLISH_ENABLED=true` and a publish-enabled platform. The rail's Scheduler
  panel sets an operator override (`POST /api/schedule/mode`) that the running
  loop reads on its next tick; Halt now uses `POST /api/schedule/halt`. Repeat
  interval is
  `cooldown_hours * stretch * 2^(cycles-1)`, capped at
  `SCHED_MAX_INTERVAL_DAYS`. One tick never selects more than one row.
- **Publish path (`src/autonomedia/publish/`)** — content-targeted:
  `run_publish` calls `check_publish_ready`, reserves one row with
  `claim_content_for_publish`, launches the handler, types the stored draft,
  clicks exactly one control, reads a permalink or timeline entry, screenshots,
  and closes with `finish_publish_attempt` as `published`, `needs_review` or
  `needs_auth`. There is no retry loop.
- **Compose check (`scheduler.compose_platform` / `POST
  /api/ideas/{id}/compose/{platform}`)** — explicit typing only. It never
  locates or clicks a submit control.
- **Session plane (`src/autonomedia/browser/`)** — `connect` opens the platform
  in the operator's own profile and waits for the human; `revoke` wipes the
  profile. Six platforms are connectable and all six have handlers. `core/sessions.session_state()` is the one session truth:
  `green` / `stale` / `expired` / `uninitialized` from the newest verification
  (connect or probe), with no browser launch on a read. A real liveness check:
  `just health` (or `GET /api/connections/health`) launches each connected
  profile headless, four at a time, and reads one authenticated-only endpoint
  with that profile's own cookies — `live`, `needs refresh` or `unknown`, with
  no typing, no clicking and no state change.
- **Platforms (`src/autonomedia/platforms/`)** — per-platform handlers behind
  `src/autonomedia/core/platform/`: `compose(content, options)` opens the
  platform composer, types the draft at human speed, and returns
  `{"status": "composed"}`. `validate_auth()` is offline and reports only local
  profile evidence.
- **Manual CLI (`src/autonomedia/run_manual.py`)** — the `create` / `approve` /
  `compose` subcommands used by the `just` recipes.
- **Operator CLI (`src/autonomedia/cli/main.py`)** — `init-db`, `run`,
  `schedule`, `pause` / `resume`, `halt` / `clear-halt`, `publish`, `connect`,
  `revoke`, `health`, `import`, `generate` (packaged as `autonomedia-ideas`).
  `scheduler` remains as an alias for `run`.
- **Web (`src/autonomedia/web/`)** — FastAPI app serving the dashboard at `/`
  and JSON under `/api`: `health`, `ideas`, `contents`, `brands`, `preview`,
  `compose`, `connections`, `schedule`, `publish`.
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
| Draft renderer | `on` (LLM) | `AUTONOMEDIA_LLM=off` for verbatim templates |
| Brand freshness threshold | `90` days | `BRAND_STALE_DAYS` |
| Publish kill switch | `false` (off) | `PUBLISH_ENABLED=true` |
| Publish-enabled platforms | `mastodon` | `PUBLISH_PLATFORMS=mastodon,x` |
| Minimum publish spacing | `30` seconds | `PUBLISH_MIN_INTERVAL_SECONDS` |
| Scheduler mode | `off` | `SCHEDULER_MODE=dry` or `live` |
| Scheduler tick | `60` seconds | `SCHED_TICK_SECONDS` |
| Daily platform caps | x 3, linkedin 1, mastodon 4, bluesky 6, threads 3, facebook 2 | `SCHED_PLATFORM_CAPS='{"x": 2}'` |
| Platform gap | `90` minutes | `SCHED_MIN_GAP_MINUTES` |
| Global gap | `15` minutes | `SCHED_GLOBAL_GAP_MINUTES` |
| Link reuse window | `72` hours | `SCHED_LINK_WINDOW_HOURS` |
| Soft pool size | `10` | `SCHED_SOFT_POOL` |
| Repeat cap | `112` days | `SCHED_MAX_INTERVAL_DAYS` |

There are no tokens to configure. Login state lives in the persistent browser
profile created by a connect — the dashboard's Platforms page or
`just connect <platform>` — and wiped by Remove or `just revoke <platform>`;
the runtime never reads, logs, or transmits cookies.

---

## Usage

All recipes live in `justfile`; every command runs through `uv`.

```bash
just init-db                    # create the SQLite schema
just connect mastodon           # headed browser, operator logs in; writes session.json
just health                     # read-only: are the connected sessions still accepted?
uv run python -m scripts.db.import_mention_registry  # one-time legacy handle import
uv run autonomedia-ideas import export.csv --batch example-2026-12-13
uv run autonomedia-ideas generate                              # fill missing drafts
uv run autonomedia-ideas schedule --json                       # queue + blocking reasons
just compose-one-shot <idea-id> mastodon # type the draft into the composer, never click
uv run autonomedia-ideas publish <content-id>                  # explicit, one click
just start                      # dashboard + scheduler, http://127.0.0.1:8000
just install-agent              # start at login (macOS LaunchAgent); uninstall-agent
```

`just start` (`autonomedia`) runs the dashboard and the scheduler loop in one process and
takes a lock next to the database, so a second copy exits with the running one's address.
The scheduler mode is a setting (Settings page), `off` by default. `just run-scheduler`
(`autonomedia-scheduler`) runs the loop alone, headless, and is refused while `start` runs.
Packaged entry points: `autonomedia`, `autonomedia-ideas`, `autonomedia-scheduler`;
`autonomedia-serve` is an alias of `autonomedia`.

### Dashboard and API

- `GET /` — the operator dashboard: a fixed rail (version, halt banner,
  connection roster, `db`/`runtime`/`tests`/`src` indicators) next to Ideas,
  Contents, Brands, Platforms and Scheduler views.
- `POST /api/ideas` — create an idea; returns `201` with the idea id.
- `GET /api/ideas?q=&status=&platform=&batch_id=&limit=&offset=` — filtered
  backlog with draft coverage (`draft_platforms`, `draft_count`,
  `latest_draft_at`) and the latest attempt per platform.
- `GET /api/ideas/summary` — the three header counts: ideas needing review,
  stored drafts and approved drafts.
- `POST /api/ideas/{id}/approve-drafts` — approve the latest draft on every
  platform for one idea; rows edited after this are not approved.
- `POST /api/ideas/{id}/pause|resume` — pause or resume every draft of an idea.
- `POST /api/ideas/{id}/approve` — legacy per-platform verification; content
  approval is separate.
- `POST /api/ideas/{id}/preview` — generate and store the first draft per
  targeted platform; nothing is composed or posted.
- `POST /api/ideas/{id}/platforms/{platform}/draft` — add a platform target and
  store its first draft; approval stays a separate decision.
- `GET /api/ideas/{id}/posts` — recorded compose and publish attempts.
- `GET /api/contents?latest_only=&q=&platform=&status=&limit=&offset=` — the
  draft matrix (search, platform, draft/approved/paused status), including
  unresolved-brand warnings and each platform's character budget.
- `PUT /api/contents/{idea}/{platform}` — store an edit as a new spec row and
  revoke earlier approvals for that pair.
- `GET /api/contents/{idea}/{platform}/variants` — every stored spec for one
  idea/platform, newest first.
- `POST /api/contents/{idea}/{platform}/rerender` — re-resolve brand handles,
  rewrite and render, then append a new unapproved spec row -> `201`.
- `POST /api/contents/{content_id}/approve|pause|resume` — approve exactly this
  draft, pause it, or clear the pause; `409` when pausing an unapproved row.
- `POST /api/contents/{content_id}/publish` — validate the gates and enqueue one
  publish attempt -> `202 {"status": "publishing"}`. `409` when publishing is
  disabled or the content is not approved/ready; `429` inside the minimum
  interval.
- `POST /api/contents/{content_id}/retry` — explicit retry, body
  `{"confirm": true}`; a stray click is inert.
- `GET /api/brands?include_archived=` — active brands by default, each with its
  baseline hashtag, per-platform handles, freshness and archive state.
- `GET /api/brands/tokens` — the `{{brand:<key>}}` tokens the operator can paste
  into an idea body.
- `GET /api/brands/coverage` — active brands and the connectable platforms where
  each has no handle.
- `POST /api/brands` — add a brand (`{"key", "display_name", "hashtag?"}`);
  `PATCH /api/brands/{key}` changes `display_name` and/or `hashtag`. A blank
  hashtag derives from the display name.
- `PUT /api/brands/{key}/handles/{platform}` — set the username and optional
  `profile_url` for one platform; the URL is displayed, never sent to a model.
- `POST /api/brands/{key}/recheck|archive|unarchive` — move the manual
  freshness stamp, or retire/restore the brand without deleting its history.
- `GET /api/schedule?probe=` — approved queue, next due instant, blocking
  reasons, selected row, and halt flag. `probe=true` runs the live health check
  first; the default is offline.
- `GET /api/schedule/next` — the next eligible content without probing.
- `POST /api/schedule/mode` — persist an operator `off`/`dry`/`live` override
  that the running loop reads on its next tick.
- `POST /api/schedule/halt` — stop scheduling until an explicit clear;
  `{"platform": "x"}` stops only that platform.
- `POST /api/schedule/clear-halt` — clear the global halt, or one platform's
  with `{"platform": "x"}`, after inspecting the cause.
- `GET /api/connections` — per-platform session status derived from `session.json`.
- `GET /api/connections/health` — read-only liveness probe: launches each
  connected profile headless and reads an authenticated-only endpoint with its
  cookies; `live`, `needs refresh` or `unknown` per platform.
- `GET /api/health` — `{version, increment, db, runtime, tests, src}`; a failing
  section degrades to `unknown` and never returns 500.

### Tests

```bash
uv run python -m pytest tests/unit tests/integration -q
uv run python -m pytest tests/e2e/use_cases -q  # needs Chromium
just check                                      # ruff + mypy
```

---

## Design Decisions

### Compose Check Never Submits

The scheduler's compose path and every platform handler's `compose()` only open
the composer and type. `PlatformHandler` has no submit method; the compose
endpoint and `Composer check` cannot click a publish control. Only
`src/autonomedia/publish/` contains submit selectors.

### Publish Is Explicit, Content-Scoped and Bounded

Publishing exists as one separate module and one endpoint. The contract:

- **Off by default.** `PUBLISH_ENABLED=false` refuses with `409` and launches no
  browser.
- **Explicit platform allowlist.** `PUBLISH_PLATFORMS` defaults to `mastodon`.
  Other handlers can publish only after the operator adds them.
- **Approved draft only.** One `contents` row must be approved and unpaused; the
  typed body is that row, verbatim.
- **Single flight.** The claim updates one content row and starts one attempt; a
  second request gets `409` instead of a second post.
- **Attempt before the click.** The `post_history` row is written before the
  browser launches, and the partial unique index rejects a second `published`
  row for the same idea/platform while one is in flight.
- **Prove it or park it.** A permalink on the page, or a matching timeline
  entry, closes the attempt as `published`; anything ambiguous becomes
  `needs_review` with a screenshot, sets the halt flag, and is never retried
  automatically.
- **No retry budget.** Publish never increments `attempt_count` or
  `MAX_ATTEMPTS`; the database lock covers the claim only.

### Scheduler Selects, Operator Decides

`SCHEDULER_MODE` defaults to `off`. In `dry` the tick logs what it would pick;
in `live` it can publish only when `PUBLISH_ENABLED=true`. The scheduler chooses
one approved content at a time using the same `schedule_view()` the rail shows,
so the operator can answer "what is next, and why not now" without reading logs.

### Brand Handles Are Data, Never Guesses

An `@handle` comes from the `brands` ledger, never from scanning the idea text.
`{{brand:key}}` is resolved for the target platform before `rewrite_for_platform`
runs; the same idea therefore renders the right account on each network. A
known brand without a platform handle falls back to its display-name hashtag; an
unknown key becomes a visible `⟨unresolved:key⟩` marker with a warning, and
publish refuses with a `409` naming the platform and token. Stored handles never
alter existing drafts: changing one does nothing until the operator explicitly
re-renders, which appends a new unapproved spec. `profile_url` is for
the operator's eyes only, and freshness moves only when a human marks it
re-checked — no request visits the profile.

### Local-First Runtime

User data and browser session cookies stay on the machine. There is no hosted
aggregator, no credential forwarding, and the whole pipeline is inspectable with
`sqlite3`.

### Official APIs Where Free, Browser Elsewhere

Where a platform offers a free official API (Mastodon and Bluesky today),
Darkwire posts through it: within the platform's rules and immune to page
redesigns. Elsewhere it drives persistent Chromium profiles with
accessibility-first selectors (`get_by_role`, `get_by_label`); the composer
check types a draft without posting, so a person can press Post.

### One Status Vocabulary

`src/autonomedia/core/status.py` is the single source of truth for idea
statuses. Draft lifecycle lives on `contents` (`approved_at`, `paused_at`,
`spec_id`) and is derived where needed.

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

### 1. Import a Batch and Generate Drafts

```bash
uv run autonomedia-ideas import export.csv --batch example-2026-12-13
uv run autonomedia-ideas generate
```

Import keeps exported ids where present, derives target platforms, extracts
links/hashtags/mentions, and skips rows without a body. Generate creates one
`contents` row per idea/platform and does nothing on a rerun.

### 2. Review and Approve

Open the Contents view, filter by platform or status, edit a draft if needed,
then approve it. Editing appends spec `N+1` and revokes the earlier approval, so
only the text on screen can be published.

Equivalent API call:

```bash
curl -s -X POST http://localhost:8000/api/contents/<content-id>/approve
```

### 3. Compose Check

```bash
just compose-one-shot <idea-id> mastodon
```

A headed Chromium window opens with the operator's saved profile, the composer
receives the draft word by word, and the process exits without clicking submit.
A `composed` row is recorded in `post_history` with a screenshot.

### 4. Publish One Approved Draft

```bash
# .env: PUBLISH_ENABLED=true
uv run autonomedia-ideas publish <content-id>
# or
curl -s -X POST http://localhost:8000/api/contents/<content-id>/publish
# -> 202 {"content_id":"...","status":"publishing","attempt":"scheduled"}
```

Or press `Publish now` on the approved row in Contents. The response is
immediate; the run happens in the background. `GET /api/ideas/{id}/posts`
shows the attempt:

- `published` — permalink stored in `published_url`, observed text and
  screenshot in `post_history`.
- `needs_review` — the click was made but the result could not be proven.
  Inspect the screenshot, fix the cause, clear the halt, then retry explicitly.
- `needs_auth` — the profile is not green; run `just connect mastodon`.

### 5. Run the Scheduler in Dry Mode

```bash
uv run autonomedia-ideas settings set scheduler_mode dry   # or: Settings page
just start
curl -s http://127.0.0.1:8000/api/schedule | jq '.selected, .halted'
```

A dry tick logs the selected content and changes nothing. Set
`SCHEDULER_MODE=live` and `PUBLISH_ENABLED=true` only when the queue has been
reviewed.

### 6. Brand Handles and Re-render

```bash
# One brand, one handle per platform
curl -s -X POST http://localhost:8000/api/brands \
  -H 'content-type: application/json' \
  -d '{"key": "openai", "display_name": "OpenAI"}'
curl -s -X PUT http://localhost:8000/api/brands/openai/handles/mastodon \
  -H 'content-type: application/json' \
  -d '{"username": "@openai", "profile_url": "https://example.social/@openai"}'
```

Write `Launching with {{brand:openai}} today.` in an idea body. Generation
resolves the token per target platform, so the same idea can mention different
accounts on Mastodon and X. A known brand with no handle for a platform gets its
display-name hashtag; unknown keys show `⟨unresolved:key⟩` and block publishing
with a `409`. If a handle changes, update it in the Brands view and press
**Re-render** on the affected draft (or call
`POST /api/contents/<idea>/mastodon/rerender`); the new spec is unapproved and
the old rows remain.

---

## Where things are

| Path | Holds |
|---|---|
| `src/autonomedia/` | store, scheduler, session plane, platform handlers, FastAPI app, CLIs |
| `frontend/` | the rail UI (`public/index.html`, `static/app.js`); no build step |
| `docs/SPEC.md` | the current functional contract |
| `docs/WORKFLOW.md` | increments, gates, closure, archival policy |
| `docs/PLAYBOOK.md` | operator procedures, verification, failure modes |
| `docs/DATA.md` | schema, including the brand ledger |
| `docs/archive/M24-closure.md` | latest closure record: brand ledger, with acceptance evidence |
| `src/autonomedia/publish/` | the one publish path |
| `src/autonomedia/content/brands.py` | explicit brand-token resolution and unresolved warnings |
| `plans/autonomedia-mvp-plan-v4.md` | M20–M23 plan of record |
| `docs/specs/M24S1.md` | M24 brand-ledger implementation contract |
| `_archive/` | frozen history (pre-M18 code, docs, tests); never imported |

Version `0.16.0`. Everything outside `_archive/` describes the shipped runtime;
`_archive/` describes the retired publishing system and must not be read as
current behaviour.
