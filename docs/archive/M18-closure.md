# M18 - Closure Record

**Milestone:** M18 - Deterministic Contents Plane, Session Health, and the No-Post Invariant
**Closed:** 2026-12-12
**Contract:** `docs/milestones/M18.md`
**Specs:** `docs/specs/M18S1.md` (compose-only runtime), `docs/specs/M18S2.md` (session plane, contents, rail)
**Verification:** `docs/verifications/V-18S2-01.md`
**Shipped:** v0.11.0 (`39b1625`), v0.10.0 (`INC-18`)

## Increments

| Increment | Scope | Spec | Shipped |
|---|---|---|---|
| INC-18 | Compose-only runtime: `post()` removed, dead deps deleted, version single-sourced | M18S1 | v0.10.0, ledger `INC-18` |
| INC-19 | Session plane, `connections`, contents matrix, deterministic drafts, rail UI | M18S2 | `39b1625`, ledger `INC-19` |

The milestone plan listed INC-18..INC-21; INC-20 (contents matrix + renderer) and
INC-21 (rail + version plumbing) were folded into INC-19 before implementation, so
the shipped set is two increments, not four.

## Why the milestone existed

M17 left two things that looked alive and were not: a publish path no operator could
reach safely, and a "rewrite" layer that sliced strings. M18 made the runtime admit
what it does - render a draft deterministically, type it into the composer at human
speed, stop - and gave the operator a rail to see and edit the drafts before any of
that happens.

## Invariants and evidence

| Invariant | Mechanism | Evidence |
|---|---|---|
| INV-1 - no submit, by construction | handlers expose `compose()`; `submit()` is a stub raising `PostingDisabled`; no `.click(` call exists under `src/autonomedia/platforms/` | `tests/unit/test_no_publish_surface.py` (`test_platform_module_never_clicks`, `test_compose_is_the_abstract_platform_contract`), `tests/unit/test_human_typing.py` |
| INV-2 - health is local evidence | `connections` + `session.json` + profile dir mtime; no browser, no request on read | `tests/unit/test_connection_status.py`, `tests/unit/test_health_api.py` |
| INV-3 - no credentials at rest | `session.json` holds `{handle, verified_at, fingerprint, last_check}`; profiles under gitignored `runtime/` | `tests/unit/test_connections_api.py`, `tests/unit/test_connect_revoke.py`, `tests/unit/test_no_publish_surface.py` |
| INV-4 - deterministic generation | template renderer, provider `template` / model `v1`, no RNG and no clock in the text path | `tests/unit/test_draft_contract.py` (`test_draft_is_byte_identical_across_runs`, `test_render_uses_no_rng_and_no_clock`) |
| INV-5 - never automate login | `connect` opens the real site and waits for the human; no credential field is filled, no sign-in control clicked | `tests/unit/test_connect_revoke.py` |

## Acceptance (M18.md items, results at closure)

| # | Item | Result |
|---|---|---|
| 1 | no `gemini`/`GEMINI` under `src/`, `.env.example`, `frontend/`, `scripts/` | pass - only stale `.pyc` caches match, no source file |
| 2 | no `dummy_token` in `src/` | pass - same: bytecode cache only, `core/security.py` is gone |
| 3 | no `.fill(` under `src/autonomedia/platforms` | pass - zero matches |
| 4 | no `.click()` on a submit/publish selector | pass - zero `.click(` calls in the platform tree at all |
| 5 | composed text equals the draft, submit clicks 0 | pass - `test_no_publish_surface.py`, `test_human_typing.py` |
| 6 | health read never constructs a browser provider | pass - `test_health_api.py::test_failing_probe_degrades_every_section_and_never_500s`; `connection_status` reads files only |
| 7 | byte-identical drafts | pass - `test_draft_contract.py::test_draft_is_byte_identical_across_runs` |
| 8 | one version source, reported by `/api/health` | pass - `test_version_single_source.py` (package, pyproject, CHANGELOG, payload) |
| 9 | `just gate` clean on a clean tree | pass at closure time (see `docs/verifications/V-18S2-01.md`) |

## State at closure

- Version `0.11.0`; `src/autonomedia/__init__.py:__version__` is the only literal.
- Tables: `ideas`, `connections`, `contents`, `post_history`, `posting_logs`.
- `/api`: `health`, `ideas` (list/create/approve/posts), `preview`, `connections`,
  `contents` (matrix + per-platform edit).
- `just check`, `just test-collect tests/`, `uv run python -m pytest -q` green;
  `just gate` clean.

## Carried caveats

- `post_history` still records every compose attempt and a successful compose sets the
  idea status to `posted`. The row means "the draft was typed into the composer"; no
  submit happened. The status name predates compose-only and is kept for continuity.
- The mutation oracle (155 killed / 21 no-tests / 8 survived) is informational; there
  is no threshold and no gate reads it.
- `docs/state.json` `run_state` is a reporting record. The lease/`ACTIVE` state was
  never exercised; nothing serialises operators.
- Frontend coverage is Playwright e2e only (`tests/e2e/use_cases/`).
- `scripts/reauth/`, `scripts/platform_management.py` and the one-shot `scripts/test_*.py`
  keep pre-existing lint debt and are outside `just check`; `scripts/checks/` is covered.

## Retired at closure

Archived under `_archive/legacy/` (frozen, not imported, excluded from ruff):
`tests/M20/` and the legacy root test scripts, `utils/`, `api/`, `core-observability/`,
the old root `milestones/` tree, `docs/SPEC.md` v1, the v1 deployment guide,
`docs/system_map_*.md`, `docs/hotfixes/`, `docs/meeting_room/`, `docs/EXPERIENCES.md`,
`docs/DOCUMENTATION_GAP_ANALYSIS.md`, `docs/TEMPLATE_ORGANIZATION.md`,
`IMPLEMENTATION_SUMMARY.md` and `autonomedia_infrastructure_report.html`.

Deleted (empty shells): `src/autonomedia/apps/`, `src/autonomedia/salvage/`,
`tests/unit/dashboard_component_test.py`, the `storage_data_fixtures` package.

## Next contract

Not started. It needs a new milestone (`docs/milestones/M{X}.md`), a new spec and a new
ledger entry with a bumped `spec_id`; the product direction is the operator's call
(`docs/WORKFLOW.md`).
