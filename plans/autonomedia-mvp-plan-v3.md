# Autonomedia MVP Plan v3 — Idea → Draft → Scheduled Publish

**Status:** M19 DELIVERED (v0.12.0, 2026-12-12; `docs/archive/M19-closure.md`).
M20 and M21 remain proposals; each starts only after operator approval, a
milestone document, and a spec with a bumped `spec_id`.

- **Date:** 2026-12-12
- **Baseline:** M18 closed 2026-12-12 (INC-18 v0.10.0, INC-19 v0.11.0),
  `docs/archive/M18-closure.md`; M19 shipped v0.12.0 (INC-20) and is the new
  starting point for M20/M21.
- **Supersedes:** the forward-looking part of `plans/autonomedia-mvp-plan-v2.md`
  (which stays as the historical INC-01..INC-17 record; it is not amended).
- **Scope:** three milestones — M19 publish transaction, M20 rewrite + review,
  M21 unattended scheduling. One platform end to end (Mastodon); other handlers
  keep compose-only behaviour.

---

## 1. Where the repo is today

The runtime can render a deterministic draft, type it into a platform composer
without submitting, and publish one approved Mastodon draft on demand. It cannot
rewrite with an LLM and cannot run on a timer.

| Capability | State at baseline | Evidence |
|---|---|---|
| Idea → per-platform draft | Works, deterministic template only | `content/render.py`, `content/drafts.py` |
| Draft → composer | Works, nothing submitted | `scheduler.py` compose loop, platform handlers |
| Rewrite with an LLM | Not in the runtime | `ai/ollama/` and `ai/openrouter/` are empty stubs |
| Publish | Works on demand; Mastodon only, behind `PUBLISH_ENABLED` | `publish/publish.py`, `POST /api/ideas/{id}/publish` |
| Schedule | `scheduled_at` exists in schema, never written or read | live `runtime/autonomedia.db` |
| Review gate | Per-platform `verification_status` plus `approved_at`; editing a stored draft revokes approval | `ideas.py`, `contents.py`, `database.approve_idea` |
| Rail | Shows drafts, preview, connections | `frontend/static/app.js` |

Known deltas that shape the plan:

- `contents` rows are immutable; `spec_id` is `v<N>`, `latest_content()` returns
  the highest `N`. An edit appends a new row. This is the draft provenance we
  reuse; no schema change is needed for rewrites.
- `post_history` is append-only; a partial unique index permits at most one
  `published` row per idea/platform. Compose attempts are `composed` or `failed`
  and never change the idea status; the legacy `record_post()` still records
  `posted` / `failed` and closes the idea, but no shipped runtime path calls it.
- `ideas` has `scheduled_at`, `attempt_count`, `last_attempt_at`,
  `verification_status` and `approved_at`; approval is cleared when a stored
  draft is replaced.
- Root `autonomedia.db` is a legacy database (109 ideas, old schema). The live
  database is `runtime/autonomedia.db`.

## 2. Goal and non-goals

**Goal:** an idea enters once, becomes a reviewed per-platform draft, and is
published by the browser at a chosen time, with proof (URL, observed text,
screenshot). The irreversible step is explicit, claimed once, and never retried
blindly.

**Non-goals for this round:**

- API posting, cross-posting to more than the verified platform, LinkedIn/X
  publish (their handlers stay compose-only).
- Remote database, broker, container deployment, multi-user operation.
- Analytics on published performance, engagement, or scheduling optimisation.
- Automatic login. Expired sessions stop the attempt and ask the operator.

## 3. Decisions

### 3.1 Browser-only transport

Publishing happens through the same Playwright profile that composes today.
The API transport was rejected for this round: it contradicts the "operate the
real UI like a human" premise of the project and hides the composer path the
runtime already proves.

Consequence: **there is no idempotency key.** At-most-once must be built in the
database: a durable claim before the click, an attempt row written before the
browser launches, and an ambiguous outcome that is never retried automatically.

### 3.2 Rewrite provider: the shared FreeLLMAPI gateway (no Ollama)

The runtime calls the OpenAI-compatible gateway already used by OMP and Orca at
`http://localhost:3001/v1`. No Ollama package, no local model download, no model
lifecycle.

Verified on 2026-12-12:

| Probe | Result |
|---|---|
| OMP provider config | `freellmapi`, base URL `http://localhost:3001/v1`; `disabledProviders: [ollama]` |
| Orca session | `OPENAI_BASE_URL` / `ANTHROPIC_BASE_URL` = `http://localhost:3001` |
| Listener | Docker container on `127.0.0.1:3001`, independent of OMP's process |
| Auth | required — `401 Invalid API key` without the bearer token |
| `GET /v1/models` | 200; catalog includes qwen, gpt-oss, llama, deepseek ids |
| `POST /v1/chat/completions` `model=auto` | 200, ~0.9 s |
| `POST /v1/chat/completions` `model=gpt-oss-20b`, `reasoning_effort=low` | 200, ~0.38 s, clean content, reasoning in a separate field |
| explicit `deepseek-v4-flash`, `qwen3.7-flash`, `deepseek-v4-pro` | 503 — no usable provider key |
| explicit `qwen-3.8-27b`, `llama-3.3-70b-fp8-fast`, `qwen2.5-coder-32b` | 429 — rate limited / cooldown |
| OMP alias `openrouter/deepseek/deepseek-v4.1-flash-1017` | 404 — an OMP alias, not a gateway id |

Model health is volatile. Treat explicit ids as operator overrides, not
contracts: default to `auto`, record the model the gateway reports, and fall
back to the template on 429/503/timeout/invalid output. Do not retry 429/503:
the gateway is shared with OMP and Orca, and the response already says when the
next key resets.

Request contract:

- `AsyncOpenAI(base_url=..., api_key=...)` from the already-declared `openai`
  dependency (currently unused).
- `chat.completions.create` with the platform-specific limit, `max_tokens=400`,
  `temperature≈0.4`, `reasoning_effort="low"`.
- Read `choices[0].message.content` only. Ignore `message.reasoning`.
- Reject empty, preamble-shaped ("thinking process", "The user says", quoted
  explanations) or over-limit output and use the template instead.

### 3.3 Review gate

Nothing publishes without `approved_at`. Approving selects the stored draft; an
edit appends a new `contents` row and requires approval again. The scheduler
requires both `approved_at` and `scheduled_at <= now + grace`.

### 3.4 One process, one browser

`autonomedia-serve` is the only long-lived process. The due loop runs in its
FastAPI lifespan; an `fcntl.flock` on `runtime/browser_profiles/.lock` prevents
a second process (CLI, old scheduler entrypoint) from driving the same profile.
The database is the queue. No broker, no worker framework.

## 4. Pipeline

```mermaid
flowchart TD
  A["Idea + optional time"] --> B["Rewrite call<br/>freellmapi chat completions"]
  B -- "ok" --> C["Draft stored in contents<br/>provider, model, spec_id"]
  B -- "429 / 503 / timeout / invalid" --> D["Template draft<br/>render_draft"]
  C --> E{"Operator review"}
  D --> E
  E -- "edit" --> C
  E -- "approve" --> F["ready_to_post<br/>approved_at set"]
  F -- "Publish now" --> G{"Atomic claim<br/>UPDATE status=ready_to_post"}
  F -- "scheduled_at due" --> G
  G -- "0 rows" --> H["skip: another owner or wrong state"]
  G -- "1 row" --> I["Auth preflight<br/>composer on same page"]
  I -- "expired" --> J["needs_auth<br/>no auto-login"]
  I -- "green" --> K["Type stored draft verbatim<br/>exactly one Publish click"]
  K --> L{"Permalink + text match?"}
  L -- "yes" --> M["published<br/>URL + observed text + screenshot"]
  L -- "no or crash" --> N["needs_review<br/>never auto-retried"]
```

## 5. State machine and invariants

Idea statuses after this round (declared in `core/status.py`; the module remains
the only source of literals):

`pending_rewrite → needs_review → ready_to_post → publishing → published`

Terminal or parked branches: `failed`, `needs_auth`, `missed`. `posted` remains
for the legacy compose recorder; no new code writes it.

Invariants:

1. Only `publish.py` clicks a Publish button. A guard test asserts exactly one
   publish call site in the source tree.
2. A claim is an `UPDATE ... WHERE status='ready_to_post' AND approved_at IS NOT NULL`
   returning exactly one row. Zero rows means skip, never force.
3. An attempt row exists before the browser launches. A process that dies after
   the click leaves `attempting`, never a phantom `published`.
4. Ambiguity (click happened, URL/text not captured) becomes `needs_review`.
   Nothing auto-retries an ambiguous attempt.
5. The text typed is the stored `contents.body`; no re-render at publish time.
6. One browser action in flight per process, and one publish per idea/platform
   (`PUBLISH_MIN_INTERVAL_SECONDS`, default 30).
7. `PUBLISH_ENABLED` defaults to false. Every test and dev session is incapable
   of posting by accident; the live smoke is an explicit act.
8. UTC everywhere; `scheduled_at` is stored and compared as timezone-aware UTC.

## 6. Data model changes (approval required)

```sql
ALTER TABLE ideas ADD COLUMN approved_at TIMESTAMP;

CREATE UNIQUE INDEX IF NOT EXISTS ux_post_history_published
  ON post_history(idea_id, platform) WHERE status = 'published';

CREATE INDEX IF NOT EXISTS ix_ideas_due
  ON ideas(status, scheduled_at);

PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;
```

Migration caveat, mandatory: `_rebuild_post_history_without_unique()` matches
**any** unique index on `(idea_id, platform)`. A partial index on
`status='published'` would match it, trigger a table rebuild on startup, and the
rebuild copies only a subset of columns (it would silently drop `content_id`,
`observed_text`, `evidence_path`). Skip indexes where `PRAGMA index_list` reports
`partial=1`, and create the partial index after the legacy rebuild. A migration
test must cover: legacy full unique index → rebuilt, partial index present,
evidence columns preserved.

No new tables. `contents` already carries `provider`, `model`, `spec_id`; a
rewrite is simply a new `spec_id` row. `post_history` gets publish statuses
(`attempting`, `published`, `needs_review`) but its schema is unchanged.

Retry semantics: `record_post()` is the compose/retry recorder and keeps its
current behaviour. Publishing gets separate functions — `claim_idea_for_publish`,
`start_publish_attempt`, `finish_publish_attempt`, `release_claim` — so a publish
attempt never increments `attempt_count` or trips `MAX_ATTEMPTS`.

## 7. Configuration

| Variable | Default | Purpose |
|---|---|---|
| `REWRITE_BASE_URL` | `http://localhost:3001/v1` | FreeLLMAPI gateway |
| `REWRITE_API_KEY` | falls back to `FREELLMAPI_API_KEY`, then `OPENAI_API_KEY` | bearer token, env only, never logged |
| `REWRITE_MODEL` | `auto` | operator override for a healthy explicit id |
| `REWRITE_TIMEOUT_SECONDS` | `20` | browser publish never waits on the LLM |
| `REWRITE_MAX_TOKENS` | `400` | room for a short reasoning preamble |
| `REWRITE_TEMPERATURE` | `0.4` | variation between ideas |
| `PUBLISH_ENABLED` | `false` | kill switch for the only irreversible action |
| `PUBLISH_MIN_INTERVAL_SECONDS` | `30` | anti-detection / shared-gateway etiquette |
| `SCHEDULE_GRACE_HOURS` | `2` | late posts allowed, later ones become `missed` |
| `SCHEDULER_POLL_SECONDS` | `60` | due-loop cadence |

Add the names (without values) to `.env.example`. `.env` is never committed.
When no key is configured, rewrites are disabled, the template is used, and
`/api/health` reports `rewrite: unconfigured` instead of failing requests.

## 8. Milestones

### M19 — Publish transaction (manual, on demand) — DELIVERED v0.12.0

Deliver:

1. **Confirmation spike (first task, time-boxed).** Publish once by hand on the
   target instance and pin the observable that proves success: permalink
   navigation with matching text, composer detach, or the profile timeline. If
   none is stable, the fallback is reading the profile immediately after the
   click and matching normalized text. Record the selector and a screenshot.
2. `src/autonomedia/publish/publish.py` with `run_publish(idea_id, platform, trigger)`.
3. Atomic claim, attempt row, auth preflight on the same page, verbatim typing,
   exactly one Publish click, URL/text/screenshot capture, `published` or
   `needs_review` finalize, claim release.
4. `POST /api/ideas/{id}/publish` → 202; 409 when disabled, unapproved, or
   already in flight; 429 inside the rate window.
5. Rail: "Publish now" with status polling; no per-platform verification matrix.
6. Guard test: one click call site, only in `publish.py`.

Acceptance checks:

- Claim race: two connections, one `UPDATE` returns 1, the other 0.
- Fixture-server E2E through the real handler: types stored draft, one click,
  records URL/text/screenshot, `published`.
- Duplicate `published` rows for one idea/platform rejected by the partial index.
- Ambiguous path: click with no URL → `needs_review`, no retry.
- Kill switch: `PUBLISH_ENABLED=false` → 409 and zero browser launches.
- **One real post on the test account**, URL recorded and verified, then deleted
  via the UI. Not in CI.

### M20 — Rewrite + review

Deliver:

1. `src/autonomedia/ai/rewrite.py`: one call, one retry-free fallback, provider
   `freellmapi`, returned model stored in `contents.model`.
2. Automatic rewrite on idea creation, plus `POST /api/ideas/{id}/rewrite` to
   regenerate (a new `spec_id` row; `latest_content` wins).
3. Validation: non-empty, ≤ platform limit, no preamble; otherwise template.
4. Approve endpoint accepts an optional draft edit and sets `approved_at` +
   `ready_to_post`; `verification_status` stops being the gate for the one
   platform.
5. Single `GET /api/timeline` joining idea + latest draft + latest attempt +
   evidence. Replaces the rail's 1+3N fetches.
6. Rail: editable textarea, Approve, Publish now, evidence link, rewrite provider
   shown per draft.
7. Health row for the rewrite provider (`configured`, `reachable`, model).

Acceptance checks (fake gateway, stdlib server, no live calls in CI):

- 200 clean → stored with `provider="freellmapi"`.
- 429 / 503 / no key / timeout → template draft, idea still creatable.
- 200 with reasoning preamble → rejected, template used.
- 200 over limit → rejected, template used.
- Edit then approve then publish types the edited row verbatim.
- One live smoke only when explicitly enabled by env.

### M21 — Unattended scheduling

Deliver:

1. Due loop in `serve` lifespan, `SCHEDULER_POLL_SECONDS=60`.
2. Due predicate: `status='ready_to_post'`, `approved_at IS NOT NULL`,
   `scheduled_at <= now`. Window `scheduled_at > now - grace`; older → `missed`.
3. Preflight at fire time: expired connection → `needs_auth`, no browser typing.
4. Startup sweep: `attempting` rows older than 5 minutes → idea `needs_review`.
5. `flock` guard; a second writer logs and takes no action.
6. Switch `serve` lifespan and `cli/main.py` off the compose loop onto the due
   loop. The legacy module stays importable and untouched until the retirement
   commit (§9); the flock in item 5 is what stops a manually started old command
   from driving the same profile in parallel.

Acceptance checks:

- Due boundary: `now-1s` publishes, `now+1s` does not.
- Grace: inside window publishes; outside → `missed`.
- Restart mid-attempt: sweep marks `needs_review`; no second click.
- Expired session: `needs_auth`, zero publish clicks.
- Restart with two due ideas: sequential, no interleaving, no double publish.

## 9. Retirement: consumers, arithmetic, measurement

All deletions happen **last**, as one commit after M21. Nothing in M19–M21
deletes a module. M21 switches the `serve` lifespan and `cli/main.py` to the due
loop and leaves the old compose loop importable but unused until this commit.
Deleting first would leave `just run-scheduler` and the tests below broken for
the whole milestone.

### 9.1 Located consumers (whole tree, caches excluded)

| Target | Consumers found | Repair |
|---|---|---|
| `scheduler.py` compose loop | `cli/main.py:19,33` (`run-scheduler`); `pyproject.toml:32` entrypoint; `justfile:39-40`; `README.md:90,160,164`; `docs/SPEC.md:29`, `PLAYBOOK.md:63`, `deployment_guide.md:29`, `root_index.json:12`; tests `test_scheduler_entrypoint.py` (2), `test_scheduler_retry.py` (4), `test_scheduler_post.py` (11), `test_operator_cli.py` (2 of 32), `integration/test_sqlite_facade.py` (4 of 6), `e2e/use_cases/test_navigation.py` (1) | remove CLI command, entrypoint, recipe; update docs; port or delete tests per 9.2 |
| `ai/ollama/`, `ai/openrouter/` | no code imports; only `docs/skeletons/` mentions unrelated legacy modules | delete the two empty packages; 0 test delta |
| `core/platform/__init__.py` `normalize_content()` and `compose()` | no imports outside `core/__init__.py` re-exports and the module itself; tests import only `core.platform.base` | delete functions and re-exports; 0 test delta; keep `PlatformHandler.normalize_content()` (used by the per-platform formatters at render time) |
| `verification_status` as publish gate | `web/routers/ideas.py` approve route; `test_ideas_approval.py` (10), `test_scheduler_retry.py` (4) | column stays; gate moves to `approved_at`; update the approval tests |
| `prepared_content` / `ai_rewrites` | schema, `scripts/ingest_content.py`, `docs/DATA.md`; no runtime writer exists | leave columns and docs alone; no code change |
| legacy root `autonomedia.db` | untracked (`git ls-files` empty); `scripts/db/migration_001.py:24` hardcodes it | not touched in these milestones; no move, no archive |

The surprising consumer is the CLI: `cli/main.py` imports `process_ready_ideas`,
and `test_operator_cli.py` pins the `autonomedia-scheduler` entrypoint. Deleting
the module without repairing both breaks `just run-scheduler` and the CLI
contract test.

### 9.2 Expected test delta

Measured baseline on 2026-12-12 with the same command CI uses
(`uv run python -m pytest --collect-only -q`): **263** in `tests/unit`,
**277** across `tests/`.

| File | Change | Expected delta |
|---|---|---|
| `tests/unit/test_scheduler_entrypoint.py` | delete with the module | −2 |
| `tests/unit/test_scheduler_retry.py` | delete; the cycle contract is superseded by the publish claim tests | −4 |
| `tests/unit/test_scheduler_post.py` | delete 10; rewrite 1 as `test_preview_renders_the_draft_publish_types` (same id, repointed) | −10 |
| `tests/unit/test_operator_cli.py` | repoint 2 tests to the new entrypoint/loop | 0 |
| `tests/integration/test_sqlite_facade.py` | port the 4 compose-path tests to the publish path; keep `test_record_post_is_retained_and_appends_newest_first` | 0 if ported, −4 if dropped (decide during retirement) |
| `tests/e2e/use_cases/test_navigation.py` | update 1 assertion about the rail | 0 |
| M19–M21 tests | new publish, rewrite, due-loop, migration tests | positive; recorded per milestone |

Net change = sum of the above plus the milestone additions. Record the exact id
list before and after; every difference must map to a row in this table.

### 9.3 Order and measurement

1. Before touching anything, save the collected id list:
   `uv run python -m pytest --collect-only -q tests > /tmp/testids-before.txt`.
2. After M21 is green and the new path is live, do the retirement as its own
   commit: module deletion, consumer repair, docs, `pyproject.toml`, `justfile`.
3. Re-collect to `/tmp/testids-after.txt`; diff the two files. Every removed id
   must be explained by 9.2; every added id by a milestone test.
4. Run `uv run python -m pytest tests/unit -q` and `tests/integration -q`, plus
   `just check`. Total count alone is not the gate — the id diff is.
5. Git history is the archive: `git rm` tracked files. The only untracked
   candidate is the legacy root database, and it is out of scope here.

Non-deletion optimisation kept in the milestones: preflight and publish share
one page and one browser launch; no extra launch per attempt.



## 10. Risks

| Risk | Mitigation |
|---|---|
| Confirmation ambiguity differs per instance | Spike first; permalink + text, else profile timeline match; otherwise `needs_review` |
| Selector drift | One handler, one fixture test, screenshot on every failure |
| Shared gateway quota (429 ~9 h observed) | No retries, one call per idea, template fallback, health flag |
| Keyless or cooled-down model ids | `auto` default, returned model recorded, operator override |
| Reasoning text leaks into the post | `reasoning_effort=low`, parse `content` only, preamble rejection |
| Session expired hours later | Preflight before typing, `needs_auth`, no auto-login |
| SQLite contention | WAL, `busy_timeout=5000`, short transactions, `flock` |
| Migration drops evidence columns | Skip partial indexes in the legacy rebuild; migration test |
| Two processes drive one profile | `flock`; one long-lived entrypoint |
| Privacy of idea text | It leaves the machine via the gateway's route; documented, acceptable for a personal tool |

## 11. Sequence and sizing

| Order | Milestone | Why this order | Rough size |
|---|---|---|---|
| 1 | M19 publish | The only irreversible seam; everything else can wait, this cannot be guessed | ~500–600 lines incl. tests |
| 2 | M20 rewrite + review | Content quality before automation; the review gate needs the publish path to exist | ~250–300 lines |
| 3 | M21 scheduling | Automation is the only slice that can post while nobody watches | ~350–450 lines |

Each milestone is independently shippable. If one has to be cut, M19 still gives
"idea → draft → publish now → evidence", and M20 still gives the full content
journey with a human click.

## 12. Open items for the operator

1. Confirm the target Mastodon instance and the test account used for the single
   live smoke.
2. Confirm that depending on the FreeLLMAPI container at runtime is acceptable.
   Default: yes, with template fallback and a health row; the app never starts
   or stops the container.
3. Approve the schema changes in section 6 (guardrails require explicit approval
   for migrations) before implementation starts.

## Appendix — checks used while writing this plan

Read-only inspection only; no source changed.

- Live schema: `sqlite3 runtime/autonomedia.db` for `ideas`, `contents`,
  `post_history`, and index list.
- Code reads: `core/status.py`, `core/database.py` (`record_post`, `save_content`,
  `latest_content`, `_migrate_schema`), `content/render.py`, `content/drafts.py`,
  `web/routers/preview.py`, `web/main.py`, `pyproject.toml`.
- Gateway probes (2026-12-12): `/v1/models`, chat completions for six ids with
  and without auth, `reasoning_effort=low`; `lsof` on port 3001.
- Collection baseline: `uv run python -m pytest --collect-only -q tests` →
  277 (unit 263). Use `python -m pytest`, as CI does; the `pytest` console
  script does not put the repo root on `sys.path`, and
  `tests/unit/test_database_migration.py` then fails to import `scripts`.
