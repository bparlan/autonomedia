# M25 - Closure Record

**Milestone:** M25 - Per-Idea Repeat Policy and Lifetime Window
**Closed:** 2026-12-14
**Contract:** `docs/milestones/M25.md`
**Spec:** the contract is the spec (INC-22..INC-24 in `.omp/work_ledger.json`)
**Verification:** `docs/verifications/V-M25-01.md`
**Shipped:** v0.17.0 (`INC-22`, `INC-23`, `INC-24`; commits `84a854b`, `8e00f66`, `4056282`)

## Increments

| Increment | Scope | Shipped |
|---|---|---|
| INC-22 | Schema self-heal, dead-column drop, `migration_001`, `0`-aware cadence resolver, lifetime window | v0.17.0, ledger `INC-22` |
| INC-23 | Policy fields on create, `POST /api/ideas/{id}/policy` | v0.17.0, ledger `INC-23` |
| INC-24 | Rail create fields, Interval Policy card, cadence detail row, `retired` chip | v0.17.0, ledger `INC-24` |

## Why the milestone existed

`ideas.cooldown_hours` reached the schema but nothing wrote it, so every idea
repeated on the hard-coded 168 h default; the one read was
`float(content.get("cooldown_hours") or 168)`, which silently turned an explicit
`0` into a week. The four memo columns on `ideas` (`last_posted_at`,
`duration_days`, `post_count`, `execution_duration`) were never written and
never read while `post_history` carried the real pacing data. Campaign content
also had no way to stop: a launch post repeated forever, and an evergreen post
could not be told apart from it. M25 makes cadence and window row values, reads
them from one source, and releases an idea's content after its window.

## Loop-closure gate

M25 did not route through `investigate-issue` or `hotfix-issue`; there is no
intermediate fix chain to re-evaluate. Three defects found before the final gate
were fixed in place: the `retired` chip had no colour rule (it now shares the
muted `blocked` tone), the new test module lost
`tests/unit/test_database_migration.py`'s upgrade coverage and was rewritten to
cover the legacy path, and a `monkeypatch` call in that test was missing its
`name=` argument (pytest reported it at collection).

## Acceptance (M25.md items, results at closure)

| # | Item | Result |
|---|---|---|
| 1 | Fresh `ideas` carries both knobs; the four dead counters are gone from `ideas` and stay live on `post_history` | pass - `test_fresh_db_has_pacing_columns_and_no_dead_idea_columns`; `execution_duration` survives on the `post_history` path |
| 2 | `_migrate_schema` drops the four dead columns idempotently; `migration_001` adds the two pacing columns idempotently | pass - `test_migration_001_adds_pacing_columns_and_repeats_cleanly` and `test_legacy_ideas_gain_pacing_columns_on_init_db_without_migration_001`; a preserved row keeps its topic |
| 3 | `repeat_interval_days` honours `cooldown_hours: 0` as `0.0`; a missing value still means 168 h | pass - `test_zero_cooldown_repeats_immediately`; the 168 h fallback is asserted through the create default in `test_create_idea_without_a_policy_uses_the_scheduler_cadence` |
| 4 | `lifetime_expires_at` is `None` until a published appearance, then first publish plus `lifetime_days` | pass - `test_lifetime_expires_at_waits_for_the_first_publish` |
| 5 | `schedule_view` exposes `cooldown_hours`, `lifetime_days`, `expires_at`, `retired`; a closed window is ineligible with reason `lifetime reached` and never selected | pass - `test_a_closed_lifetime_retires_the_row_until_the_policy_is_cleared` and `test_a_finite_lifetime_inside_the_window_stays_eligible` |
| 6 | `POST /api/ideas` echoes both fields; `POST /api/ideas/{id}/policy` returns 200, 404 for an unknown id, 422 for out-of-range values | pass - `test_create_idea_echoes_and_persists_an_explicit_policy`, `test_create_idea_without_a_policy_uses_the_scheduler_cadence`, `test_policy_endpoint_returns_404_for_an_unknown_idea`, `test_policy_endpoint_rejects_out_of_range_values` |
| 7 | A policy change leaves platform approvals and stored draft bodies untouched | pass - `test_policy_change_keeps_the_platform_approval_and_stored_draft` |
| 8 | The rail create form sends both fields; the Interval Policy card writes them; the detail row shows `Cadence`; the schedule shows a `retired` chip | pass - two e2e tests plus the manual smoke recorded in `V-M25-01` |

## State at closure

- Version `0.17.0`; `src/autonomedia/__init__.py:__version__` remains the only
  literal. `docs/CHANGELOG.md` carries the release under `[0.17.0] - 2026-12-14`.
- Schema: `ideas.cooldown_hours REAL DEFAULT 168` and
  `ideas.lifetime_days REAL DEFAULT NULL` (evergreen); the four memo columns are
  gone. `post_history` keeps `execution_duration` and the evidence columns; no
  new table was added.
- `/api`: `POST /api/ideas` accepts the two fields and
  `POST /api/ideas/{id}/policy` writes them together. `schedule` rows carry
  `cooldown_hours`, `lifetime_days`, `expires_at` and `retired`; the schedule
  list names `lifetime reached` among a retired row's blocks.
- Rail: cadence and window fields on create, an Interval Policy card on the idea
  detail row, `Cadence` in the detail line, and a `retired` chip that renders in
  the muted `blocked` tone.
- `just check` is clean (ruff, mypy on 19 source files); full pytest 563,
  integration 9, e2e 15 — recorded in `docs/verifications/V-M25-01.md`.
- Ledger: 24 of 24 increments `VERIFIED`; `.omp/run_state.json` idle.
- Trailing state: this record, the milestone status line, `docs/state.json` and
  the roadmap pointer are the closure artifacts.

## Carried caveats

- No live Mastodon/LinkedIn/X publish was attempted; retirement is a selection
  decision, so the publish path stays as M19 left it.
- `cooldown_hours` is a floor, not a fixed period: the pool stretch still
  multiplies it and clamps at `SCHED_MAX_INTERVAL_DAYS`. Observing that clamp
  needs a multi-week clock and is asserted at the unit level only.
- `0` is an explicit floor and keeps meaning "due on the next tick": the
  resolver branches on `is None`, so a stored `0.0` survives as `0.0` and only
  a missing or `NULL` value falls back to 168 h.
- A pre-M25 database self-heals on open: the four memo columns and their values
  are discarded. Nothing read them, so no audit trail is lost.
- The chip tone was checked once by computed style in the manual smoke; the e2e
  suite does not assert colours.
- `scripts/db/migration_001.py` stays additive and optional for operators;
  `init_db` alone repairs an older file.

## Retired at closure

`tests/unit/test_database_migration.py` is deleted: two of its tests pinned the
pre-M25 `ideas` column set that this milestone intentionally removes, and its
live contract moved into `tests/unit/test_interval_policy.py`.
