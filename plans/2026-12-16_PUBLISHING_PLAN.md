# Production Plan — Autonomedia as a daily publishing tool

Date: 2026-12-16 (rev 2 — production-readiness re-evaluation)
Status: proposed; each phase starts on operator confirmation
Process: lean — one change note only when schema or an invariant changes; `just verify` is the oracle.

## 0. Design stance

Autonomedia is a **single-operator desktop service**: it runs while the laptop is open, posts through
signed-in browser profiles, and must never embarrass the operator in public. Production-ready means:

1. **Safe by default** — nothing reaches the network or a composer that the operator did not enable;
   nothing outside this machine can drive it.
2. **Explainable** — every decision (posted, skipped, halted) is a stored event with a reason.
3. **Self-healing within limits** — it recovers from sleep, crashes and expired sessions by *stopping
   cleanly and telling you*, never by guessing.
4. **Operator-tunable without code** — anything you would change in a normal week is a setting in the
   UI, validated, audited, effective on the next tick.
5. **Agent-friendly** — behaviour lives in small registries (settings, platforms, event kinds, alert
   rules); adding one is one entry, and a contract test fails if docs, UI or API disagree.

## 1. Audit findings (2026-12-16)

| # | Finding | Severity | Phase |
|---|---|---|---|
| F1 | Server binds `0.0.0.0:8000` with no auth, no Host/Origin check (`web/main.py`). Anyone on the same Wi-Fi, or any web page you open (cross-site POST / DNS rebinding), can approve and publish. | **Critical** | 0 |
| F2 | ~25 operator knobs are env vars (`SCHED_*`, `PUBLISH_*`, `BRAND_STALE_DAYS`, `COMPOSE_HOLD_SECONDS`, platform URLs); changing one needs a restart and leaves no audit trail. No timezone setting exists. | High | 0 |
| F3 | Web and scheduler are two processes started separately; nothing guarantees a single scheduler instance. | High | 0 |
| F4 | Schema migration is column introspection inside `_migrate_schema`; no `PRAGMA user_version`, no backup before migrating, no scheduled backup at all. | High | 0 |
| F5 | Session truth split: `connections.status` vs `session.json` with 24 h TTL — queue already reads Mastodon/X as expired. | High | 2 |
| F6 | Logs go to stderr only; `posting_logs` never written; no heartbeat. | High | 1 |
| F7 | Ambiguous publish sets a **global** halt. | Medium | 2 |
| F8 | Five declared dependencies have zero imports: `aiofiles`, `structlog`, `jsonlines`, `python-telegram-bot`, `python-multipart`. | Low | 0 |
| F9 | Static paths are cwd-relative (`frontend/static`, `frontend/public/index.html`). Starting from another directory breaks the UI. | Low | 0 |
| F10 | 48 `async` routes call synchronous SQLite. Fine at this size; matters once the scheduler shares the loop. | Low | 0 |
| F11 | Profiles report different browser UAs (Chrome 120 vs 148). | Low | 2 |
| F12 | No retention: screenshots, logs and history grow unbounded. | Low | 1 |

## 2. Configuration model (the "UTC+2 is a setting" principle)

Three tiers, one precedence rule: **code default < settings (DB) ; env only for boot, secrets and the emergency brake.**

| Tier | Lives in | Contents | Changed by |
|---|---|---|---|
| Boot / secrets | `.env` | `AUTONOMEDIA_DB_PATH`, `BROWSER_DATA_DIR`, `AUTONOMEDIA_HOST` (default `127.0.0.1`), `AUTONOMEDIA_PORT`, `FREELLMAPI_BASE_URL`, `FREELLMAPI_API_KEY`, **`AUTONOMEDIA_SAFE_MODE`** | editing `.env`, restart |
| Settings | `settings` table, validated by one registry | everything an operator tunes (below) | Settings page or CLI; audited as events |
| Constants | code | protocol facts (permalink patterns, composer selectors, char limits) | a code change + test |

`AUTONOMEDIA_SAFE_MODE=1` forces publishing off whatever the DB says — the brake that still works when
the UI or the DB is wrong.

**Settings registry** — one Python list; each entry: `key, type, default, bounds, group, help`.
It generates API validation, the Settings form, the docs table and a contract test. Adding a setting =
one entry.

| Group | Settings (default) |
|---|---|
| General | `timezone` — IANA name, input pre-filled from the browser (`Intl…resolvedOptions().timeZone`), validated by `zoneinfo`; DST handled. Default from the browser at first run. |
| Publishing | `scheduler_mode` (`off`/`dry`/`live`), `publish_enabled` (false) |
| Windows | posting windows, list of `HH:MM–HH:MM` in `timezone` (`09:00–11:00, 13:00–14:00, 18:00–20:00, 23:00–01:00`) |
| Per platform | `enabled_for_publish`, `daily_cap` (x 3, linkedin 2, mastodon 4, bluesky 6, threads 3, facebook_pages 2), `min_gap_minutes` (90), `instance_url` |
| Pacing | `global_gap_minutes` (15), `link_window_hours` (72), `link_window_scope` (global) |
| Lifecycle | `recurring_max_gap_days` (30), `variant_reserve` (2), `similarity_threshold` (0.85), `session_max_age_hours` (24) |
| Content | `brand_stale_days` (90), `compose_hold_seconds`, `llm_enabled` (true), `llm_model` (auto), `llm_reasoning_effort` (low) |
| Retention | `events_days` (365), `screenshots_days` (90), `backups_keep` (14) |

Env vars replaced by settings are read **once** as a seed on first migration, then ignored; a startup
warning names any that are still set.

## 3. Decisions (locked 2026-12-16)

| # | Decision |
|---|---|
| D1 | One `content_state()` function: `draft → approved → eligible → published → used`; side states `paused`, `needs_review`, `failed`, `archived`. A test per transition. |
| D2 | Idea kinds `one_shot` (default) and `recurring`. `RefLink` + `SelfPromotion` are recurring: visible **on every targeted platform at least once per `recurring_max_gap_days` (30)**. Overdue first. |
| D3 | Every repeat is a fresh, approved rewrite; a variant is spent per platform when published. |
| D4 | Turn-taking with a seeded shuffle; seed `date + platform`, logged. |
| D5 | Posting windows from settings, in `timezone`; missed windows skipped, no catch-up burst. |
| D6 | Ideas staggered across platforms (link window). |
| D7 | Ambiguous publish halts that platform only. |
| D8 | Session probed before each publish; alerts in the left panel. |
| D9 | Archive, never delete, once history exists; timeline of past + 7-day forecast. |
| D10 | Text, links, tags. No media. |
| D11 | Reserve of 2 approved unused variants per recurring idea × platform. |

**Load check:** 28 recurring ideas × 6 platforms = 168 posts/month (~1 per platform per day), so
~5–6 approvals/day steady state and 336 for the first reserve fill. LinkedIn default cap raised to 2
so a missed day doesn't push ideas overdue. Fast review (Phase 4) is a requirement.

## 4. Architecture target

```
autonomedia (one command, one process, single-instance lock)
├── FastAPI on 127.0.0.1  ── Host/Origin guard ── /api/*, rail UI, Settings
├── Scheduler task (lifespan)  ── tick → decide → event → (publish)
├── Job runner task (lifespan) ── `jobs` table: rewrite, probe, backup, retention
└── SQLite (WAL) ── versioned migrations, nightly backup, integrity check
```

- **One process**: `autonomedia` starts web, scheduler and job runner; `fcntl` lock file prevents a
  second instance. Graceful shutdown: no new claims; an in-flight attempt is left for stale recovery.
  Optional launchd agent to start at login.
- **Jobs, not threads or brokers**: a `jobs` table (`kind, payload, status, run_after, attempts,
  last_error`) drained by one asyncio worker with per-kind concurrency 1. Rewrite generation, session
  probes, backups and retention are jobs, so the UI never blocks on the model, and a crash resumes.
- **Sync DB off the loop**: route handlers become plain `def` (FastAPI threadpool) or wrap calls in
  `asyncio.to_thread`; the single connection + `RLock` stays.
- **Sleep/wake aware**: a tick gap > 2× tick interval writes a `wake` event, skips windows already
  closed, re-probes sessions before the next publish.
- **Time**: stored UTC everywhere; converted only at the edges with `zoneinfo`.

## 5. Phases

Each increment has an acceptance that is a command or a test.

### Phase 0 — Production foundation
- **P0.1 Lock the door (F1).** Bind `127.0.0.1` by default; middleware rejects non-allowlisted `Host`
  and any state-changing request whose `Origin`/`Sec-Fetch-Site` is cross-site.
  Accept: tests for foreign Host → 400, cross-site POST → 403, same-origin POST → 2xx.
- **P0.2 Settings registry + page + timezone (F2).** `settings` table, registry, `GET/PUT /api/settings`,
  Settings page grouped as §2, env seeding, `AUTONOMEDIA_SAFE_MODE`.
  Accept: contract test — registry keys == API schema == form fields == docs table; invalid timezone → 422; change emits `setting_changed` event.
- **P0.3 One process (F3, F9).** `autonomedia` entry point with lifespan tasks and instance lock; package-relative static paths.
  Accept: second start exits non-zero with a clear message; UI serves from any cwd.
- **P0.3b Start at login (decided).** `just install-agent` writes `~/Library/LaunchAgents/<label>.plist`
  (`RunAtLoad`, `KeepAlive` on crash only, stdout/stderr to `storage/logs/`); `just uninstall-agent`
  removes it. The Settings page shows "started by launchd" vs "started by hand".
  Accept: `launchctl print gui/$UID/<label>` shows the job running after login; a crash restarts it once the lock is free.
- **P0.4 Versioned migrations + backups (F4).** `PRAGMA user_version`, ordered migrations in `scripts/db/` style modules, `VACUUM INTO` backup before every migration and nightly, retention by `backups_keep`, `integrity_check` in `/api/health`.
  Accept: migrating a copy of today's DB is idempotent; restore drill documented in PLAYBOOK and run once.
- **P0.5 Hygiene (F8, F10).** Remove unused deps and dead modules; routes off the event loop.
  Accept: `just verify` green; `uv tree` shows the removals.

### Phase 1 — Observability
- **P1.1 `events` table** (replaces `posting_logs`): `ts, kind, platform, idea_id, content_id, attempt_id, data`. Kinds are a registry; unknown kind = test failure.
- **P1.2 JSONL log file** `storage/logs/autonomedia.jsonl` with size rotation.
- **P1.3 Heartbeat + `GET /api/rail`** — one payload for the left panel.
- **P1.4 Left panel** (polls every 20 s, pauses when tab hidden):

| Block | Content |
|---|---|
| Version · mode | `v0.x` · `off / dry / live` · SAFE MODE badge when set |
| Scheduler | running / stale (heartbeat > 2 ticks) · current or next window in local time |
| Next up | platform · time · idea |
| Platforms | six signals: green (probed + verified) · amber (session aging / not verified) · red (expired / halted) · grey (publishing disabled); `today/cap` |
| Counts | needs approval · approved queue · recurring overdue · runway days |
| Alerts | newest first; optional browser notification |
| Last activity | last 5 events → timeline |

- **P1.5 Stats** (`autonomedia stats` + page): posts per platform/day, success vs ambiguous, click-to-proof time, probe failures, queue depth, runway, recurring compliance (% of ideas inside 30 days per platform).
- **P1.6 Retention job (F12)** per settings.

### Phase 2 — Platform readiness
- **P2.1 One session truth (F5):** probe job before publish; `connections` derived from the same function as the queue.
- **P2.2 Per-platform halt (F7).**
- **P2.3 Consistent browser identity (F11).**
- **P2.4 Supervised first post per platform:** Bluesky → Threads → LinkedIn → Facebook Pages → X; checklist connect → probe → composer check → approve one → manual publish → proof → operator looks → enable in Settings. Evidence in `events`.

### Phase 3 — Lifecycle model
- **P3.1** Idea `kind`, `min_gap_days`, `max_gap_days`; migrate `RefLink`/`SelfPromotion` → recurring.
- **P3.2** `content_state()` (D1) — rail, queue and API read only this.
- **P3.3** Variant spending per platform; archive instead of delete.

### Phase 4 — Rewrite reserve and review
- **P4.1** Reserve job keeps `variant_reserve` per recurring idea × platform, rate-limited.
- **P4.2** Mechanical checks before review: exact link present; brand tokens resolved; within limit; `difflib` similarity < threshold vs earlier variants. Failure → `rewrite_rejected` event, regenerated later.
- **P4.3** Review queue: checks visible, `j/k` navigate, `a` approve, `r` reject, bulk approve per idea when all checks pass.

### Phase 5 — Scheduler v2
- **P5.1** Windows from settings in `timezone`; wake handling; no catch-up.
- **P5.2** Priority: overdue recurring → seeded turn-taking → within caps/gaps.
- **P5.3 30-day simulation test** (the most valuable test in the repo): fixture of today's 28 ideas × 6 platforms, simulated clock with laptop-closed gaps; asserts caps never exceeded, nothing outside windows, no duplicate text per platform, every recurring idea ≤ 30 days per platform when approvals keep up, alerts raised when they don't.
- **P5.4** Forecast API (real selector on a simulated clock, 7 days) + Timeline page (past events ← now → forecast).
- **P5.5** Alert rules registry: expired session, halted platform, recurring due < 3 d without approved variant, runway < 7 d, scheduler stale, overdue recurring, backup failed, SAFE MODE on.

### Phase 6 — Go live
- Dry week; compare `tick_decision` events with the forecast.
- Mastodon live → one platform per week when its stats are clean.
- Weekly review from the Stats page.

### Phase 7 — Hot topics (after Phase 6 is stable)

Research runs **only on click**, as a job; every run is archived and browsable.

**Sources (v1: free, no API key, read-only).** A `SOURCES` registry; each source is toggled and
parameterized in Settings (watch terms, subreddits, region).

| Source | Endpoint | Signal | Notes |
|---|---|---|---|
| Google News RSS | `news.google.com/rss/search?q=<terms>+when:1d&hl=&gl=&ceid=` | news coverage for watch terms + ledger brands | item links are Google redirect URLs; store as-is, resolve only when opened |
| Google Trends "Trending now" RSS | `trends.google.com/trending/rss?geo=<region>` | what is spiking in a region | replaces `pytrends` |
| Hacker News | `hnrss.org/frontpage` or the official Firebase API | tech audience, points + comments | |
| Reddit RSS | `reddit.com/r/<sub>/top/.rss?t=day` | community votes | descriptive User-Agent, low frequency |
| Mastodon trends | `<instance>/api/v1/trends/tags`, `/trends/links` | native signal on a posting platform | public, no sign-in |
| Bluesky trending | `public.api.bsky.app/xrpc/app.bsky.unspecced.getTrendingTopics` | native signal on a posting platform | unspecced endpoint: may change; failure isolated |

Rejected: **Bing News Search API** (Microsoft retired the Bing Search APIs in 2025);
**NewsAPI.org** free tier (development-only licence, delayed articles — not "hot");
**pytrends** (unofficial scraper, frequently rate-limited by Google); **newspaper3k** (unmaintained —
if full text is ever needed, use `trafilatura`, on demand for one selected topic, never in bulk).

**Pipeline (one job per click)**
1. Fetch enabled sources concurrently, per-source timeout, cached by URL hash for the run window;
   a failing source writes an event and the run continues, marked `partial`.
2. Normalize to items: `title, url, source, published_at, signal (votes/rank), snippet`.
3. Dedupe in code: canonical URL, then title similarity.
4. Cluster with the model: input is item ids + titles + snippets; output is topics that **cite item ids**.
   Code drops any topic whose cited ids do not exist (grounding rule — no source, no topic).
5. Model writes per topic: 2–3 sentence context and suggested tags.
   **Brand relationships are matched in code** against the ledger, not by the model.
6. Store: `research_runs(id, started_at, finished_at, status, source_stats)`,
   `research_items(id, run_id, source, url, title, snippet, published_at, signal)`,
   `topics(id, run_id, title, context, tags, item_ids, brand_keys, idea_ids)`.

**Topics page**: run list (archive) → topic cards (title, context, sources with time and signal,
suggested tags, related brands, related ideas) → "Use topic" opens a prefilled `one_shot` idea with a
comment field and platform picks → normal draft → check → approve. `ideas.source_topic_id` keeps lineage.

Storage keeps titles, snippets and links only — no article bodies. `AGENTS.md` AI policy gains
"operator-triggered topic clustering and summarization of fetched sources". New HTTP dependency is
declared in `pyproject.toml` in the same increment.

## 6. Production-ready definition

Autonomedia is production-ready when, over **14 consecutive days live on all enabled platforms**:

- zero duplicate posts, zero posts outside windows, zero cap breaches (from `events`);
- every recurring idea published on every targeted platform within 30 days, or an alert raised earlier;
- ambiguous outcomes < 5 % of attempts, each resolved by the operator within a day;
- the scheduler survived sleep/wake and a restart without operator repair;
- a backup restore drill passed;
- `just verify` green on every commit, including the 30-day simulation.

## 7. Agent-friendly conventions

- Registries over scattered constants: settings, platforms, event kinds, alert rules, job kinds.
- Contract tests keep registries, API schema, UI and docs in step — drift becomes a red test, not a report.
- One increment = one concern with an allowlist and an acceptance command; the scope gate stays.
- `AGENTS.md` names `just` recipes, not harness-specific tools.

## 8. Decided after rev 2
- Start at login via launchd (P0.3b).
- Phase 7 sources: the free, keyless set in Phase 7; paid APIs only if these prove thin.
