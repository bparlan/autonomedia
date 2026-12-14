# M24 - Closure Record

**Milestone:** M24 - Brand Ledger and Platform-Handle Rendering
**Closed:** 2026-12-14
**Contract:** `docs/milestones/M24.md`
**Spec:** `docs/specs/M24S1.md`
**Verification:** `docs/verifications/V-24S1-01.md`
**Shipped:** v0.16.0 (`INC-21`, commit `e8fc4d2`)

## Increments

| Increment | Scope | Spec | Shipped |
|---|---|---|---|
| INC-21 | Brand ledger, per-platform handle resolution, re-render, variants, Brands rail | M24S1 | v0.16.0, ledger `INC-21` |

## Why the milestone existed

M20 generated one draft per platform, but every handle in that draft was free
text. The legacy `mention_registry.json` held the real accounts, yet its
`EntityNormalizer` replaced names globally in already-generated prose and was
never wired into the runtime. A wrong handle could therefore ship, and fixing
one meant editing drafts by hand. M24 makes one brand registry the only source
of handles, resolves it before rewriting, and stores only rendered text.

## Loop-closure gate

M24 did not route through `investigate-issue` or `hotfix-issue`. There is no
intermediate fix chain to re-evaluate; the implementation was verified directly
through `V-24S1-01`, and two display defects found during the manual UI smoke
were fixed before the final gate run.

## Acceptance (M24.md items, results at closure)

| # | Item | Result |
|---|---|---|
| 1 | Registry imports once without loss; `twitter` folds onto `x` and a second import inserts nothing | pass - `test_import_mention_registry.py` (3 tests); existing rows are never overwritten |
| 2 | `EntityNormalizer` and its test are deleted; no free-text auto-detection remains | pass - module and test removed; only `{{brand:<key>}}` resolves |
| 3 | Tokens resolve before `rewrite_for_platform`, per platform and case-insensitively | pass - `test_draft_brands.py` (13 tests) |
| 4 | Unknown key or missing platform handle renders `⟨unresolved:<key>⟩`, warns, and blocks publish with 409 | pass - resolver/draft tests plus `check_publish_ready` preflight |
| 5 | `profile_url` is stored and displayed but never passed to the model | pass - resolver reads only `username`; rewrite signature takes no profile URL |
| 6 | Brands rail with per-platform columns, stale chip and archive instead of delete | pass - `test_brands_rail.py` (4 e2e tests) |
| 7 | Freshness moves only on operator re-check; no network verification | pass - `POST /api/brands/{key}/recheck` is the only writer of `checked_at` |
| 8 | Handle edits never alter stored drafts; re-render appends an unapproved row | pass - `test_contents_variants.py` and `test_brands_rail.py` assert byte-identical history |
| 9 | Contents can list every `spec_id` variant for an idea and platform | pass - `GET /api/contents/{idea_id}/{platform}/variants`, numeric ordering |
| 10 | `init_db` stays idempotent and order-independent; no `ALTER` on `contents` | pass - fresh-path double init plus schema probe |

## State at closure

- Version `0.16.0`; `src/autonomedia/__init__.py:__version__` remains the only literal.
- Tables: `brands`, `brand_handles` (both `CREATE TABLE IF NOT EXISTS`),
  alongside the existing `ideas`, `connections`, `contents`, `post_history`
  and `posting_logs`. `contents` gained no column.
- `/api`: adds `brands` CRUD, `coverage`, `tokens`, `rerender`, `variants`;
  existing `ideas`, `preview`, `connections`, `contents`, `publish`, `schedule`
  surfaces are unchanged.
- `just check`, full pytest (540), integration (9) and e2e (13) are green as
  recorded in `docs/verifications/V-24S1-01.md`.
- Trailing state: `INC-21` is `VERIFIED`; this record and the milestone, state
  and roadmap pointers are the closure artifacts.

## Carried caveats

- Importing an existing registry is an explicit operator step:
  `uv run python -m scripts.db.import_mention_registry`. A fresh database starts
  with an empty Brands page until brands are created or imported.
- No live Mastodon/LinkedIn/X publish was attempted. The unresolved-marker gate
  is verified at the preflight boundary; live publishing remains as M19 left it.
- The e2e suite exercises the `checked_at IS NULL` stale branch because the
  public API cannot age a timestamp; the older-than-window boundary is covered
  by a unit test.
- There is no profile-URL or network verification by design; freshness is
  operator attestation.
- The rail's Versions list is read-only by design. Re-rendering is an explicit
  operator action and appends a new unapproved spec.
- Hashtag library and mention/reply tracking remain out of scope; inbound
  polling or scraping would be required for the latter.

## Retired at closure

`src/autonomedia/content/transforms/entity_normalizer.py` and
`tests/unit/test_entity_normalizer.py` are deleted. The legacy
`mention_registry.json` remains as the seed source for the one-time import.
The pre-M24 brainstorm brief is archived at
`_archive/egm-brainstorm-posting-library/concepts_brief.md`.
