# Autonomedia – Full-Stack UI Product Brief

## 1. Usable Simple Product Concept
A **full-stack, SQLite-first autonomous publishing web application** featuring a modern UI dashboard. Users can create ideas, approve/reject drafts per platform, manage connected platforms, view posting history and real-time health status, and trigger posts directly from the UI. The FastAPI backend orchestrates SQLite persistence and executes Playwright-driven browser automation in-process when posting is triggered. No external daemons, Docker, or external DB are required.

## 2. Minimal Salvage Set (≈ 1 200 LOC, ~6 000 tokens)
| Module | Reason to Keep |
|--------|----------------|
| `src/autonomedia/core/database.py` | SQLite CRUD, schema, connection handling. |
| `src/autonomedia/ai/rewrites.py` | Content adaptation per platform. |
| `src/autonomedia/browser/provider.py` | Playwright session wrapper. |
| `src/autonomedia/platforms/*/task_handler.py` (X, LinkedIn, Mastodon) | Platform‑specific posting logic (browser automation, token limits). |
| `src/autonomedia/run_manual.py` | One‑shot CLI entry point (glues DB, verification, handlers). |
| `src/autonomedia/core/posting_routine.py` | Business rules (TTL, random delay, cooldown). |
| `src/autonomedia/core/worker.py` | Async queue, retry/back‑off, error handling. |
| `src/autonomedia/scheduler.py` | Simple perpetual scheduler for continuous operation. |
| `src/autonomedia/core/platform/__init__.py` & `core/platform/base.py` | Platform registry and abstraction layer. |
| `src/autonomedia/checks/healthcheck.py` & `src/autonomedia/api/health.py` | Real health endpoint (after minor fix). |
| `src/autonomedia/web/app.py` + `src/web/templates/*.html` (optional) | FastAPI UI & Jinja templates for optional dashboard. |

All other code (agents, apps, duplicate handlers, dead storage modules, asyncpg remnants, test files, and most documentation) can be removed or archived.

## 3. First Metacontext Round Workflow Order (Increment Sequence)
1. **Refactor DB Access** – Wrap the synchronous SQLite client in a tiny async façade (`async def get_pool()`, `async def store_idea(...)` etc.) and add a thread‑safe lock or per‑task connections (addresses critical risk from Lens6).
2. **Delete AsyncPG Artifacts** – Remove `scripts/_archive/database/client.py`, `scripts/checks/*`, and any stale `asyncpg` imports.
3. **Consolidate Platform Handlers** – Drop the wrapper modules in `src/autonomedia/handlers/`; import directly from `platforms/*/task_handler.py`. Ensure `core/platform` registry populates `PLATFORM_HANDLERS` correctly.
4. **Add Missing Schema Elements** – Extend `database/schema.py` with `attempt_count`, `last_attempt_at`, `execution_duration` columns and create the `platforms` table with an `is_paused` flag. Run migration script via `just init-db`.
5. **Align Status Values** – Change `record_post` to write `status='published'` on success (or adjust health monitor to look for `'success'`).
6. **Fix Health Endpoint** – Implement real DB ping and platform‑health read in `checks/healthcheck.py`; point `/api/health` in `web/app.py` to this function.
7. **Add Modern Frontend** – Set up a React (or Vue) project in `frontend/` with core UI components for idea creation, platform management, approval queue, posting history, and health overview. Configure it to communicate with the FastAPI backend via REST endpoints.
8. **Expose Posting API** – Implement a FastAPI endpoint `/api/post/{idea_id}` (or `/api/queue/run`) that invokes the Playwright provider to post the specified idea synchronously or via a background task, returning success/failure status.
9. **Wire CLI & Scheduler** – Update `run_manual.py` to use the async DB façade, expose `just post-one-shot <idea-id>` and `just create-idea …`. Ensure `scheduler.py` can also trigger posting via the new API if needed.
10. **Add Minimal Observability** – Standardise logging with `structlog` (or plain `logging`) across all modules; optionally enable `PassiveHealthMonitor.run()` from the scheduler.
11. **Run Verification Gates** – Execute `just check` (ruff + mypy) and a targeted test collection (`just test-file tests/test_one_shot.py`) to confirm the one‑shot flow works.
