# AUTONOMEDIA — Design-vs-Code Drift Report

- Generated: 2026-11-26
- Skill: `egm-drift-report`
- Scope: `docs/SPEC.md`, `docs/FRAMEWORK.md`, `docs/DATA.md` vs working tree
- Constraint honored: no source files modified; report only.

## Missing Features

Design-specified items with no corresponding implementation found in code.

| Design item | Spec source | Code evidence |
|---|---|---|
| `ideas` table (campaign-level Idea entity, core of MVP "Idea" feature) | `docs/DATA.md:84`, `docs/SPEC.md:170` | No `CREATE TABLE ideas` anywhere in `src/`; grep for `ideas` matches only `content`-table columns and doc text. Only `content`, `post_history`, `platform_health` exist (`src/database/schema.py`, `src/autonomedia/core/database.py`). |
| Dashboard domain routes: `/`, `/content`, `/platforms`, `/rewrites`, `/registry`, `/analytics`, `/review` | `docs/FRAMEWORK.md:554-561`, `docs/SPEC.md:233-249` | `src/web/app.py` defines only `GET /api/health` and `GET /health` (lines 7, 12). Zero domain routes. |
| Command Center / AI Review / Platforms / Analytics UI domains | `docs/FRAMEWORK.md:303-308` | No implementations; no templates or components beyond `health.jsx`. |
| Jinja2 templates set (`base.html`, `content.html`, `dashboard.html`, `index.html`, `registry.html`, `review.html`, `rewrites.html`, partials) | `docs/FRAMEWORK.md:457-469` | No `src/web/templates/` exists; only `docs/templates/` (design docs, not app templates). |
| API routers `src/autonomedia/web/api/{comments,content,likes}.py` | `docs/FRAMEWORK.md:563-566` | Directory absent; no such modules. |
| Session-recovery operator notify + pause-on-invalid-auth | `docs/FRAMEWORK.md:754-762` | No implementation found in worker/secretary code. |

## Incomplete Models

Partial implementations that deviate from design.

| Model | Design | Actual | Divergence |
|---|---|---|---|
| `PostingSecretary` worker | Polls `approved`, generates AI rewrites per platform, validates via `ModerationAdapter`, stages `prepared` (`docs/FRAMEWORK.md:686-692`) | `src/autonomedia/agents/posting_secretary/worker.py` — class exists but `process_new_ideas`/`process_verified_content` bodies are syntactically broken (orphaned `)` at lines 41, 46; empty function bodies) | Non-runnable stub; no rewrite generation, no dispatch, no validation loop. |
| `PostingExecutor` / `PostingWorker` | Polls `ready_to_post`, verifies `post_history`, executes browser automation, verifies post, promotes `published` (`docs/FRAMEWORK.md:693-699`) | `src/autonomedia/apps/worker/posting_executor.py` — `PostingWorker` with `publish_mastodon` dispatch and `published` transitions present | Partial: Mastodon-only dispatch; X/LinkedIn/Bluesky/Threads/Facebook adapters absent from executor path. |
| Database layer | `src/autonomedia/database/client.py` + `schema.py` (`docs/FRAMEWORK.md:345`, `docs/DATA.md`) | Lives at `src/database/client.py` + `schema.py` (legacy path) AND a second copy at `src/autonomedia/core/database.py` with divergent schemas (`cooldown_hours` column not in DATA.md) | Duplicate DB layer; schemas diverge; `src/autonomedia/database/` empty. |
| AI rewrite module | `ai/rewriting/{base,gemini,context}.py` | Present (`src/autonomedia/ai/rewriting/base.py`, `gemini.py`, `context.py`) plus extra `ai/rewrites.py` and providers `openrouter/`, `ollama/` not in design | Superset; extra providers undocumented. |

## Logic Shortcuts

Simplified code paths omitting design-specified checks.

| Design requirement | Source | Shortcut found |
|---|---|---|
| Whitelist registry validation before `ready_to_post` (`src/autonomedia/content/mention_registry.json`) | `docs/SPEC.md:226-229`, `docs/DATA.md:111-114` | Registry file lives at `src/autonomedia/content/mention_registry.json` (matches spec path), but `PostingSecretary` — the component that must validate — is a broken stub; no call to validation in any runnable path. |
| Concurrent-approval safety via row locking / `FOR UPDATE` | `docs/FRAMEWORK.md:101-103` | No locking primitives found in worker/secretary/executor; status check-then-write race unguarded. |
| Single-pass status building (no separate filtering) | `docs/FRAMEWORK.md:105-107` | Not implemented (secretary stub). |
| Structured JSON logs with required fields (`timestamp, platform, task_id, worker_id, status, duration, screenshot_path, retry_count, error_metadata`) | `docs/FRAMEWORK.md:704-708` | `structlog` configured in secretary worker; required-field schema not enforced anywhere; executor logs `content_published` event without the full field set. |
| Screenshot capture on failure + success, DOM snapshot on failure | `docs/FRAMEWORK.md:743-746` | No screenshot/DOM-snapshot code found in executor or handlers. |
| Exclusion audit trail for excluded platforms | `docs/FRAMEWORK.md:748-750` | No exclusion logging found. |

## Architectural Divergence

Structural mismatches: module layout, naming, paths.

| Design says | Actual | Impact |
|---|---|---|
| Web entry `src/autonomedia/web/main.py`; templates `src/autonomedia/web/templates/`; React `src/autonomedia/web/ui/dashboard/health.jsx` (`docs/FRAMEWORK.md:348-353, 526-527`) | App entry is `src/web/app.py` (outside `autonomedia` package); `health.jsx` at `src/autonomedia/web/ui/dashboard/health.jsx` only; no templates dir | M20 "3-layer" compliance target and recovery plan Phase 5 both reference wrong paths; imports break. |
| `src/autonomedia/database/` (client, schema) | Empty dir; real DB code at `src/database/` and `src/autonomedia/core/database.py` | 22+ test import sites target deleted path; pytest collection fails in 8 modules (218 collected, 8 errors: `ModuleNotFoundError: src.autonomedia.database`, `NameError: sys`, `IndentationError`). |
| `browser/profiles/` platform-isolated Chromium profiles (`docs/SPEC.md:124-137`, `docs/FRAMEWORK.md:256-266`) | No `browser/` or `runtime/` dirs exist | Profile isolation unverifiable; M20 invariant untestable. |
| `storage/{logs,screenshots,exports}/` (`docs/FRAMEWORK.md:627-632`) | Only `storage/data/` exists | Logs/screenshots/exports locations missing. |
| Milestone docs under `docs/milestones/{specs,verifications,reviews,archive}` (`docs/FRAMEWORK.md:480-500`) | Milestones at repo-root `milestones/M{X}/` + `milestones/archive/` | Doc layout diverges; tooling may miss artifacts. |
| `scripts/checks/{check_health,check_platforms,check_status,verify_health,verify_telegram,check_all_platforms,check_data,check_db}.py` (`docs/FRAMEWORK.md:381-388`) | `scripts/checks/` contains `check_directory_structure.py`, `compliance_reporting.py`, `verify_legacy_cleanup.py` (M20-era scripts) | Operational check scripts from design absent. |
| Milestone state: active M20 (`milestones/M20/M20.md`); plan cites M20 | `docs/state.json` says `active_milestone: M17`; `docs/ROADMAP.md` marks M4 "Stabilization" active | Triple drift on which milestone is current. |

## Notes

- Evidence commands (run this session, tree state as of 2026-11-26): `find src -name app.py`, `grep -rn "CREATE TABLE" src/database src/autonomedia/core/database.py`, `uv run pytest tests/ --collect-only -q` (218 collected, 8 errors), `git status --porcelain`, `git worktree list`, `ls /tmp/autonomedia-snapshot-backup/`.
- No source files were modified in producing this report.
