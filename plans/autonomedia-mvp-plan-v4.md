# Autonomedia Plan v4 — Idea library, per-content approval, paced publishing

**Status:** proposed, 2026-12-13. No implementation starts until this file is
reviewed and its milestones are approved one by one.

- **Baseline:** v0.13.0 (`95c5657`) plus the connection-health work. M19 closed
  (`docs/archive/M19-closure.md`).
- **Supersedes:** the forward-looking M20/M21 sections of
  `_archive/2026-12-16_P0.5/plans/autonomedia-mvp-plan-v3.md`. v3 remains the historical INC-01..INC-20
  record and is not edited.
- **Scope:** import the existing idea CSV, generate per-platform contents, gate
  publishing on per-content approval, pace repeats with backoff, and extend the
  publish path from one platform to six.
- **Hard invariants carried over:** nothing posts without an approved content
  row; the browser is the only publishing path; the operator's own login is the
  only way in; health is derived live, never from storage.

---

## 1. Verified baseline (what the code actually does today)

| Capability | State at baseline | Evidence |
|---|---|---|
| Approval unit | Idea-level only. `ideas.approved_at`; `contents` has no approval columns. | `core/database.py` contents DDL, `approve_idea`, `contents.py` PUT |
| Publish target | `latest_content(idea_id, platform)` — approving A then editing to B publishes B. | `publish/publish.py`, `content/drafts.py` |
| Repeats | Blocked twice: a partial unique index allows one `published` row per `(idea_id, platform)`, and the duplicate guard rejects any prior `published` row. | `ux_post_history_published`, `publish/publish.py` |
| Rewrites | Cached forever: `ensure_draft` returns the newest stored row and never regenerates. | `content/drafts.py` |
| Scheduling | `scheduled_at`, `cooldown_hours` and `contents` are never read; the scheduler composes every 60 s and publishes nothing. | `scheduler.py`, `core/database.py` `get_ready_ideas` |
| Platform coverage | 6 connectable, 3 renderable/composable/publishable; x headless is blocked by a bot wall. | `core/config/platforms.py`, `content/render.py`, `platforms/*/task_handler.py` |
| Tagging | Hashtags and mentions are stored on the idea and never passed to rewrite or render. | `content/drafts.py`, `content/render.py` |
| Import | No CSV importer exists; the 30-row export is untracked runtime data. | repo tree, `.gitignore` |

Consequences that force schema work rather than glue:

1. Idea status cannot represent "three contents on three platforms, one posted,
   one paused, one never approved". `finish_publish_attempt` parks the idea as
   `published`, removing it from `get_ready_ideas` forever.
2. The `(idea_id, platform)` unique index makes a repeat physically impossible,
   even after the guard is fixed.
3. Approval cannot be attached to text while the only approval bit lives on the
   idea and publish resolves the latest text at call time.

---

## 2. Confirmed decisions

| Decision | Value |
|---|---|
| Per-platform daily caps | x 3, linkedin 1, mastodon 4, bluesky 6, threads 3, facebook_pages 2 |
| Minimum gap per platform | 90 minutes |
| Global minimum gap | 15 minutes |
| Same-link window | 72 hours across all platforms |
| Repeat policy | forever, exponential backoff, absolute interval cap 112 days |
| Pool soft limit | 10 approved contents per platform; above it the repeat base stretches linearly |
| Disclosure | generated, not left to approval: `#ad`-class line on every RefLink content |
| Approval unit | one content row; bulk approve per idea is a UI affordance, not a second gate |
| Import | 28 of 30 CSV rows; duplicates preserved; 2 empty rows skipped |
| Pacing signal | own publish history only; no timeline scraping, no engagement models |

Config keys (all read in `core/config/settings.py`, env-overridable):
`SCHEDULER_MODE` (`off` | `dry` | `live`), `SCHED_PLATFORM_CAPS` (JSON),
`SCHED_MIN_GAP_MINUTES`, `SCHED_GLOBAL_GAP_MINUTES`, `SCHED_LINK_WINDOW_HOURS`,
`SCHED_SOFT_POOL`, `SCHED_MAX_INTERVAL_DAYS`, `SCHED_TICK_SECONDS`.
`PUBLISH_ENABLED` stays the master kill switch; a live attempt requires both
`PUBLISH_ENABLED=1` and `SCHEDULER_MODE=live`.

---

## 3. Target model

### 3.1 Schema delta (additive, idempotent)

| Table | Change | Why |
|---|---|---|
| `contents` | add `approved_at TIMESTAMP`, `paused_at TIMESTAMP` | approval and pause attach to the exact text |
| `ideas` | add `paused_at TIMESTAMP` | pause the whole idea without deleting it |
| `connections` | add `paused_at TIMESTAMP` | pause a platform on the rail |
| `runtime_flags` (new) | `name TEXT PRIMARY KEY, value TEXT, updated_at TIMESTAMP` | persisted global halt; no config reload required |
| `post_history` | drop `ux_post_history_published`; add `ux_post_history_content ON post_history(content_id) WHERE status IN ('attempting','published') AND content_id IS NOT NULL` | one in-flight or successful attempt per content; retries allowed after `failed`/`needs_*` |
| `post_history` | add `ix_post_history_pacing ON post_history(status, last_posted_at)` | pacing queries stay O(index) |

No derived state is stored. Content status, idea status, next-due and blocking
reasons are computed from `approved_at`, `paused_at`, history rows and the clock.

Approval invariant: appending a newer `contents` row for the same
`(idea_id, platform)` clears `approved_at` on every earlier row of that pair
(the existing edit-revokes-approval rule, moved from idea to content). Publishing
reads the content id, never "latest".

### 3.2 Content lifecycle

```mermaid
flowchart TD
  G[generated: approved_at null] -->|operator approves| A[approved]
  G -->|operator edits: new spec_id, clears approval| G
  A -->|operator pauses| P[paused]
  P -->|operator resumes| A
  A --> S{gates: platform live, idea/platform not paused,<br/>credit left, gaps met, next_due reached, link free}
  S -->|blocked| W[waiting, reason surfaced]
  S -->|allowed| T[claim: attempting]
  T -->|permalink + observed text + screenshot| H[published row]
  T -->|auth or verification failure| R[needs_auth / needs_review: halt + operator]
  T -->|transient failure| F[failed: retry after 15 min, 3 per day]
  H -->|next_due = last + interval| A
```

First publish of a content waits only for a credit and the gaps; the interval
applies to repeats. That is the difference between a campaign and a rotation.

### 3.3 Idea status becomes editorial, not publication

`pending_rewrite`, `ready_to_post`, `needs_review` stay as editorial states.
`publishing` and `published` are no longer written by publish. The rail derives
"has approved contents", "next due" and "last published URL" from contents and
history. Existing `published` ideas are not migrated back into rotation
automatically; they re-enter only when an operator approves a content row for
them (M20 handles the two duplicates and the bare-URL rows explicitly).

---

## 4. Pacing algorithm

### 4.1 Eligibility for one content on one tick

All must hold, with `now` injected (never `datetime.now()` inside the logic):

1. `contents.approved_at IS NOT NULL AND contents.paused_at IS NULL`
2. `ideas.paused_at IS NULL` and the platform's `connections.paused_at IS NULL`
3. platform health is `live` (the existing probe, cached per tick)
4. `published` rows for that platform in the last 24 h < cap
5. `now - last published on that platform >= 90 min`
6. `now - last publish anywhere >= 15 min`
7. `now >= next_due(content)`
8. no `published` row with the same `ideas.link_url` on any platform in 72 h

Gates 4-6 are pure SQL over `post_history`; gates 7-8 need the idea join. All of
them are cheap indexed reads; no browser is launched until an attempt is chosen.

### 4.2 Selection

Among eligible contents, pick the **most overdue** (`min next_due`, tie-break
oldest `approved_at`, then content id). One content per tick, globally; the
platform gap makes a second tick a no-op. Stable jitter of ±15 min derived from
the content id hash prevents a midnight thundering herd without randomness in
tests.

### 4.3 Repeat interval

```
pool      = approved, unpaused contents on the platform
stretch   = max(1, pool / SCHED_SOFT_POOL)
base      = ideas.cooldown_hours / 24            # default 168 h -> 7 days
cycles    = published count for this content id
interval  = min(base * stretch * 2^min(cycles, 4), 112 days)
next_due  = last_published_at + interval
```

`cooldown_hours` stops being dead schema and becomes the per-idea rotation base.
With this library after import, mastodon/x/bluesky/threads carry 28 contents
each (`stretch = 2.8`, base 19.6 d), linkedin/facebook 12 each (`stretch = 1.2`,
base 8.4 d); repeats run 19.6, 39.2, 78.4, 112, 112… days on the large
platforms. First posts clear the 136-content queue at roughly 7 days of caps.

### 4.4 Failure and halt

- `needs_auth` / `needs_review`: write a history row, set `runtime_flags.halt=1`,
  stop the loop. Operator clears the flag explicitly; nothing auto-resumes.
- transient `failed`: retry after 15 min, at most 3 times per content per day,
  then park the content and halt.
- stale `attempting` older than 10 min (crash between submit and verify): mark
  `needs_review`, halt. The operator checks what actually appeared on the
  platform. Verification keeps the observed text, URL and screenshot path in
  history for that decision.
- `POST /api/publish` and the CLI accept a **content id**, not idea+platform.

---

## 5. Milestones

Each milestone is independently shippable and reversible; no milestone starts
until the previous one has passed its acceptance checks.

### M20 — Import and per-content approval (nothing posts)

**Change**

- `ingestion/csv_import.py`: idempotent upsert by idea id; type → platform
  defaults; hashtag/mention/link extraction; `needs_review` for the two
  sensitive rows; generated body (or `needs_review` fallback) for the four
  bare-URL rows.
- CLI `import <csv> [--dry-run]`; never writes the CSV.
- Schema delta for `contents.approved_at|paused_at`, `ideas.paused_at`
  (idempotent `ALTER TABLE` guard; no data backfill).
- `save_content` clears approval on the previous spec of the same pair.
- `database.approve_content(content_id)`, `pause_content`, `get_contents(idea_id)`;
  `POST /api/contents/{id}/approve`, `/pause`, `/resume`.
- Rewrite runs per platform once, producing `spec_id` v1..; body-hash dedupe
  prevents duplicate rows on rerun.

**Acceptance**

- `import --dry-run` reports 30 rows / 28 importable; a second real run changes
  nothing and adds no ideas.
- 136 contents exist after generation (`16 RefLink × 4 + 12 SelfPromotion × 6`);
  approving one writes `approved_at` on exactly that row; editing it creates a
  new spec and clears approval; nothing launches a browser.
- `just check`, unit + integration tests green.

**Rollback** — drop the added columns/indexes via the migration's down path;
imported rows are deletable by `batch_id`.

### M21 — Paced scheduler, repeats, and content-targeted publish

**Change**

- Replace `ux_post_history_published`; new unique index and pacing index.
- `scheduler.py`: eligibility, selection, interval and halt logic from §4;
  compose loop removed from the scheduler (compose becomes an explicit preview
  action).
- `publish/publish.py`: preconditions read the content row; `finish_publish_attempt`
  no longer writes `published` on the idea and no longer calls `record_post`
  (history is the single record); claim uses the unique index.
- `claim_content_for_publish(content_id)`, `next_due(content)`, `schedule_view()`.
- CLI: `run` replaces `scheduler`; `pause <idea|platform>` / `resume`;
  `halt` / `halt --clear`; `schedule [--json]`.
- `GET /api/schedule` returns queue rows with `next_due` and the blocking
  reason; `POST /api/publish` takes `content_id`.

**Acceptance (dry mode, fake publisher)**

- Backoff sequence 19.6, 39.2, 78.4, 112, 112 days for the sample content;
  first post ignores the interval.
- Caps and gaps hold under a synthetic backlog: after a 48 h outage at most one
  day's cap is released, never the backlog.
- Two concurrent claims on one content: exactly one succeeds; recomputing the
  queue after a simulated crash mid-submit halts with `needs_review`.
- Same `link_url` from two ideas is serialised by the 72 h window.
- Live mode remains Mastodon-only; other platforms stay compose-only until M22.

**Rollback** — `SCHEDULER_MODE=off`; recreate the old unique index (migration
keeps a `down` statement) and drop the new ones.

### M22 — Six-platform compose and publish

**Change**

- Handlers for `bluesky`, `threads`, `facebook_pages`: `format_post`,
  `CHARACTER_LIMITS`, `compose`, submit/verify/permalink, same interface as
  `MastodonHandler` (`core/platform/base.py`).
- `content/render.py`: constraints for all six; disclosure line per platform
  (reserved inside the limit); skip appending a link/hashtag already present.
- Rewrite prompt: per-platform audience/approach block, hashtags/mentions/link
  injection, length validation with one retry then deterministic template.
- Per-platform publish enablement flag; each platform flips only after the
  operator approves one real test post and the health probe is `live`.

**Acceptance**

- Formatting/limit tests per platform, including disclosure presence and no
  duplicate link/tag; prompt includes tags; oversize output is rejected before
  compose.
- Each new platform composes in a headed run without submitting; publishing is
  disabled by flag until its test post is approved.
- No handler locates or clicks a submit control outside the verified publish
  path.

**Rollback** — per-platform flags off; handlers are additive files.

### M23 — Operator surface and closure

**Change**

- Rail: per-idea content cards (status, spec, next due, last URL, pause);
  schedule view with blocking reasons; bulk approve per idea; halt banner.
- Docs: `docs/DATA.md` schema, `docs/SPEC.md` requirements, `docs/PLAYBOOK.md`
  operating cadence, failure reasons, pause scopes; README commands; CHANGELOG.
- Remove dead paths after M21: legacy compose scheduler loop, the now-unused
  `record_post` export if nothing else calls it, `scheduled_at` writes.

**Acceptance**

- Operator can answer "when will this post and why not now" from the rail
  alone; bulk approve never approves an edited row; halt is visible globally.
- Full suite, `just check`, and a dry run over the imported library green.

**Rollback** — UI and docs revert independently; the schedule endpoints are
additive; M23 carries no schema change and no irreversible action.

---

## 6. Import mapping

30 rows; 2 have empty bodies and are skipped (Substack, Patreon). 16 RefLink
rows get `mastodon, x, bluesky, threads`; 12 SelfPromotion rows get all six.

| CSV anomaly | Rows | Handling |
|---|---|---|
| Numbered ids (`001`…) | 21 | preserved as idea ids for traceability |
| Empty ids | 9 | deterministic `csv-<sha1(type+body)[:16]>` |
| Repeated links | 8 link groups (BariaDAO ×3, Grass ×3, and six pairs: MetaMask, Teaching, Linktree, Personal, digiTale, Audius) | kept as separate ideas; the 72 h link window serialises one link across ideas |
| No body | 4 bare-URL rows | generated one-liner from topic + link; `needs_review` if model unavailable |
| Graphic/war references, self-promo tone | 003, 019 | imported as `needs_review`; no rewrite until cleared |
| Inline link `⬇ URL` | 27 | `link_url` extracted, body untouched; render skips re-appending |
| Inline hashtags/mentions | 17 rows each | copied to `ideas.hashtags`/`mentions`; body untouched; render appends only if absent |

`batch_id = import-2026-12-13` makes the whole import reversible.

---

## 7. Risks and mitigations

| Risk | Mitigation |
|---|---|
| X blocks headless browsers | scheduler for x runs headed; documented operational requirement; x publish stays flagged until proven |
| DOM churn breaks submit/verify | verification requires observed text + permalink + screenshot; failure halts instead of retrying blindly |
| Double post after a crash | unique attempt/published index on `content_id`; stale attempt halts for operator review |
| Platform rate limits or account flags | hard caps, 90 min gap, no burst after downtime |
| LLM output exceeds limits or drops tags | pre-compose validation, one retry, deterministic template fallback |
| Longer repeats mean content looks abandoned | backoff is per content, queue is most-overdue-first; operator can pause/resume; no auto-retirement |
| Disclosure harms reach | `#ad`-class line is short and platform-specific; it is a policy choice, not hidden |
| Imported duplicates look spammy | 72 h link window plus per-platform gaps; duplicates share the same link |
| Index migration on a populated DB | migration checks for duplicate `content_id` published rows first and aborts loudly |

---

## 8. Test strategy

- Unit, fake clock and fake publisher: gates, caps, gaps, link window, backoff,
  selection fairness, stale attempt, halt/clear, approval invalidation.
- Import: dry-run counts, idempotency, anomaly mapping, no CSV writes.
- Migration: idempotent apply, duplicate guard, down path restores the old index.
- Renderers: per-platform limits, disclosure, tag/link dedupe, oversize reject.
- Integration: scripted tick over a seeded library, asserting the exact publish
  order and that nothing posts in dry mode.
- No test performs a real submit. `just check` + `uv run python -m pytest`
  are the gates for every milestone.

---

## 9. Explicit non-goals

No timeline scraping or engagement-driven pacing, no analytics ingestion, no
media/alt-text generation, no per-platform timezone scheduling, no automatic
retirement, no API posting, no cross-posting identical text without per-platform
content rows, no changes to the browser session plane.

---

## Validation record — 2026-12-13

Pre-implementation validation only; no code was changed.

- **Export counts recomputed** from `docs/n8n-autonomedia_db_1.csv` (read-only):
  30 rows, columns `id,topic,type,post_text,status`; 16 RefLink + 14
  SelfPromotion; 2 empty bodies (Substack, Patreon?); 21 numbered ids / 9 empty;
  4 bare-URL rows; 27 rows contain a URL; 17 rows carry hashtags and 17 carry
  mentions; 8 link groups repeat. `16×4 + 12×6 = 136` arithmetic holds.
- **Source facts re-read**: `latest_content`, `cooldown_hours`,
  `ux_post_history_published`, `ensure_draft`, `HANDLERS`,
  `CHARACTER_LIMITS`, `PUBLISHABLE_PLATFORMS`, `format_post`/`compose`,
  `CONNECTABLE_PLATFORMS` all exist where cited. `scheduled_at` is never
  written. `record_post` is still called by `finish_publish_attempt`; M21 now
  names that call explicitly. No `SCHED_*` config key exists yet.
- **Structure check**: sections 1-9 present; M20-M23 each carry Change,
  Acceptance and Rollback; one mermaid block, fences balanced; no TODO/TBD or
  placeholder text; every referenced path exists in the tree.
- **Scope check**: no publishing path, no schema, no code touched by this
  validation. Plan stays proposed until the operator approves M20.

## Implementation record — 2026-12-13

M20 shipped as `0.14.0`; M21-M23 shipped as `0.15.0` and are closed.

- **Import run** (`AUTONOMEDIA_LLM=off`, throwaway DB): `total 30, inserted 28,
  existing 0, skipped 2, needs_review 2, bare_urls 4`; the two blank-body rows
  are skipped, 003/019 are parked for review, and the four URL-only rows keep
  their link.
- **Generation run** on the same DB: `ideas 28, created 136, skipped 0,
  needs_review 0, failed 0`; rows per platform: `mastodon 28, x 28, bluesky 28,
  threads 28, linkedin 12, facebook_pages 12`; percent one content row per
  idea/platform, no empty bodies. A second `generate` reports `created 0`.
- **Approval contract**: approving one row leaves the other row for the same
  idea/platform untouched; storing an edit clears both old approvals; pause on
  an unapproved row is `409`; resume clears only `paused_at`.
- **M21 acceptance**: repeat backoff, caps and gaps, 72 h link window,
  content-targeted claim, stale-attempt halt and `schedule_view` are covered by
  unit tests; the scheduler no longer runs a compose loop.
- **M22 acceptance**: all six handlers implement the shared handler interface
  and appear in `CONNECTABLE_PLATFORMS`; compose-only contract tests cover
  truncation and tag/link reservation. Publishing stays flag-gated per
  platform; no headed vendor validation was performed for Bluesky, Threads or
  Facebook Pages, so first live use is the selector probe.
- **M23 acceptance**: rail shows status, spec, next due, last URL and blocking
  reasons; bulk approve ignores edited rows; halt is global. `record_post`,
  `mark_posted` and `get_ready_ideas` remain exported for legacy
  direct-database callers, as documented in the M19 closure; no shipped runtime
  path calls them. `scheduled_at` is never written.
- **Gates**: `just check` (ruff + configured mypy) clean; `uv run python -m
  pytest tests/unit tests/integration -q` -> 386 passed; `uv run python -m
  pytest tests/e2e/use_cases/test_navigation.py -q` -> 5 passed; JS bundle
  builds.
- **Live DB**: 28 ideas, all `batch_id='example-csv-2026-12-13'`; 136 generated
  contents; no `post_history` rows; no development test topics remain.
