# M19 - Closure Record

**Milestone:** M19 - Bounded Operator-Triggered Publish
**Closed:** 2026-12-12
**Contract:** `docs/milestones/M19.md`
**Spec:** `docs/specs/M19S1.md`
**Verification:** `docs/verifications/V-19S1-01.md`
**Shipped:** v0.12.0 (`INC-20`)

## Increments

| Increment | Scope | Spec | Shipped |
|---|---|---|---|
| INC-20 | Publish transaction, `approved_at`, partial unique index, compose status correction | M19S1 | v0.12.0, ledger `INC-20` |

## Why the milestone existed

M18 removed the publish path to make the no-submit invariant true by
construction. That left the operator unable to finish the job, and it left a
documented inconsistency: a successful compose wrote `posted`, a status whose
name describes publishing. M19 restores one narrow, explicit publish path for
Mastodon and makes compose record what it actually did.

## Invariants and evidence

| Invariant | Mechanism | Evidence |
|---|---|---|
| INV-6 - publishing is off unless explicitly enabled | `PUBLISH_ENABLED` default false, checked in pure preflight | `test_publish_preflight.py::test_disabled_kill_switch_rejects_even_a_publishable_idea`, `test_publish_api.py::test_publish_rejects_when_kill_switch_is_off` |
| INV-7 - one claim, one browser | conditional `UPDATE` to `publishing`; losers get 409 | `test_publish_preflight.py::test_claim_moves_idea_to_publishing_exactly_once`, `test_publish_api.py::test_second_request_cannot_schedule_a_second_attempt` |
| INV-8 - a crash is visible | `attempting` row appended before launch | `test_publish_preflight.py::test_start_attempt_records_attempting_before_finishing_as_needs_review` |
| INV-9 - evidence, not optimism | permalink or timeline fallback; otherwise `needs_review` | `test_publish_e2e.py` (three cases) |
| INV-10 - one published row per pair | partial unique index, idempotent `init_db` | `test_publish_preflight.py::test_partial_index_rejects_a_second_published_row`, `test_init_db_is_idempotent_with_existing_published_rows` |
| INV-11 - editing revokes approval | `save_content` clears `approved_at` for a replacement draft | `test_contents_api.py::test_editing_an_approved_idea_revokes_approval`, `test_publish_preflight.py::test_editing_a_stored_draft_revokes_approval_until_reapproved` |
| INV-12 - compose is not publish | `record_compose` writes `composed`/`failed` and never touches the idea status; dedupe by draft id | `test_scheduler_post.py` (compose set), `test_sqlite_facade.py` |

## Acceptance (M19.md items, results at closure)

| # | Item | Result |
|---|---|---|
| 1 | kill switch off refuses before a browser | pass |
| 2 | every preflight gate refuses | pass - eight rejection tests |
| 3 | single atomic claim | pass |
| 4 | `attempting` before launch | pass |
| 5 | permalink or fallback confirms publish | pass - integration double |
| 6 | unprovable publish is `needs_review` | pass |
| 7 | auth wall is `needs_auth` | pass - preflight/transaction tests |
| 8 | one `published` row per pair; idempotent init | pass |
| 9 | edit revokes approval, first draft does not | pass |
| 10 | compose writes `composed`, keeps status, dedupes | pass |
| 11 | API schedules exactly one attempt | pass |
| 12 | one guarded click site | pass - `test_no_publish_surface.py`, publish tests |

## State at closure

- Version `0.12.0`; `src/autonomedia/__init__.py:__version__` remains the only literal.
- Tables: `ideas` (now with `approved_at`), `connections`, `contents`,
  `post_history` (partial unique `published` index), `posting_logs`.
- `/api`: `health`, `ideas` (list/create/approve/posts), `preview`,
  `connections`, `contents`, `publish`.
- `just check`, full pytest, integration, e2e and the scope gate are green as
  recorded in `docs/verifications/V-19S1-01.md`.

## Carried caveats

- Publishing is Mastodon-only and requires a live operator check; CI uses a
  recording page double.
- No retry queue: a `needs_review` idea is retried only by another explicit
  request after the interval.
- `needs_auth` requires the operator to reconnect; no automatic re-auth.
- The legacy `record_post()` and `posted` status remain for direct-database
  callers, but no shipped runtime path calls them.
- Frontend coverage is Playwright e2e only.

## Retired at closure

Nothing. The pre-M18 publishing system stays under `_archive/`.
