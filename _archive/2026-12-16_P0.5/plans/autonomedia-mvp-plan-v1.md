# Autonomedia MVP Plan v1

Source: `egm-brainstorm` output at root `concepts_brief.md` (7 Goldfish personas, 6 assessment topics).
This plan is the frozen contract for MVP progression. All increments execute under the `.omp/` state plane
(`run_state.json`, `work_ledger.json`) with `ladybug-gate` scope enforcement.

---

## 7 Goldfish Persona Decisions

| # | Persona | Topic | Key Decision |
|---|---------|-------|-------------|
| 1 | Evergreen Keeper | Duration model | Evergreen default + 168h cooldown before re-post. Ideas persist; scheduler manages reuse. Adds `last_posted_at`. |
| 2 | Secure Vault | Auth storage | Start with env vars (`os.getenv()` in `core/config/settings.py`). Add `auth_token` column to `platforms` table; encryption plan for Phase 2. Keep `_get_auth_token()` abstraction point. |
| 3 | CRUD Curator | Idea CRUD API | POST `/api/ideas` (create) + GET by status. No UPDATE/DELETE — use status pipeline: `pending_rewrite` → `ready_to_post` → `posted` → `published`. Add `GET /api/ideas?status=ready_to_post` for scheduler. |
| 4 | Scheduler Architect | ON/OFF + status | Per-platform `is_paused` on `platforms` table respected by scheduler. Graceful start/stop API. Process only `ready_to_post` ideas; track `attempt_count`, `last_attempt_at`, `execution_duration`. |
| 5 | Rewrite Economist | Rewrite skip vs include | Generate all rewrites in one API call (current `trigger_post` behavior). Add `rewrite_mode: "full" \| "economy"` per platform flag. Defer per-platform skip selection. |
| 6 | Navigator | Left menubar | 3-section sidebar: Ideas, Platforms, Scheduler. Health card in header. Collapsible for mobile; HTML/CSS only, uses existing API routes. |
| 7 | Synthesis Coordinator | Integrated plan | Phase order: DB migration → API expansion → handler cleanup → menubar → scheduler integration → observability. |

---

## 6 Assessment Topic Decisions

| Topic | Decision | MVP Scope |
|-------|----------|-----------|
| Duration model | Evergreen + 168h cooldown | Scheduler respects cooldown before re-post |
| Auth storage | Env vars + future DB encryption | Start simple; migration path documented |
| Idea CRUD | Create + read by status | POST + GET/list by status |
| Scheduler ON/OFF | `is_paused` + start/stop API | Per-platform pausing |
| Rewrite skip | Generate all in one call | Single call, economy mode flag |
| Left menubar | 3-section sidebar | Ideas + Platforms + Scheduler |

---

## Increment Breakdown (work_ledger.json)

| ID | Title | Allowlist (max 2 files) | Test Command |
|----|-------|------------------------|--------------|
| INC-03 | DB migration: duration + status fields on ideas table | `src/autonomedia/core/database.py`, `scripts/db/migration_001.py` | `just test-file tests/unit/test_database_migration.py` |
| INC-04 | API: POST /api/ideas + GET by status | `src/autonomedia/web/routers/ideas.py`, `tests/unit/test_ideas_api.py` | `just test-file tests/unit/test_ideas_api.py` |
| INC-05 | Scheduler: skip rewrite, post base_content | `src/autonomedia/scheduler.py`, `tests/unit/test_scheduler_post.py` | `just test-file tests/unit/test_scheduler_post.py` |
| INC-06 | Frontend: left menubar (Ideas, Platforms, Scheduler) | `frontend/public/index.html`, `frontend/static/app.js` | `just test-e2e` |
| INC-07 | Scheduler: is_paused + cooldown via last_posted_at | `src/autonomedia/scheduler.py`, `tests/unit/test_scheduler_pause.py` | `just test-file tests/unit/test_scheduler_pause.py` |
| INC-08 | Observability: standardized logging + health metrics | `src/autonomedia/core/logging.py`, `tests/unit/test_logging.py` | `just test-file tests/unit/test_logging.py` |

---

## HITL Orchestration Contract

Each increment runs through phases 2→5:

- **Phase 2** — Worktree provisioning + state lock (ACTIVE)
- **Phase 3** — Subagent TDD loop (RED/GREEN/LINT), skip gates/formatters
- **Phase 4** — `ladybug-gate` scope check + mutation oracle → VERIFIED or BLOCKED
- **Phase 5** — `egm-drift-report` pre-merge audit + full `just gate` → merge → state IDLE

User approves every phase transition. Orchestrator never yields "ready to continue?" — it advances immediately after approval.

State plane: `.omp/run_state.json`, `.omp/work_ledger.json`. Graph: `.omp/graph/autonomedia.lbug`.
