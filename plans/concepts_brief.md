# concepts_brief.md — EGM Brainstorm (2026-11-26)

Topic: full-project awareness + re-evaluate 2026-11-26_DRIFT_REPORT.md.

## Lens results

| Lens | Status | Key takeaway |
|---|---|---|
| catalyst | done | Unified Content Engine: collapse `ideas`+`content` into one `content` table (`idea_id`/`type`), one DB module, one poll loop replacing 5 posting loops. Dashboard-Centric Core: web entry into package as `autonomedia/web/main.py`, Jinja2-only (no React build), delete `src/web/app.py`. |
| ux | done | Minimal surface: Command Center (`/`) first, then AI Review (`/review`). Analytics page = completeness-for-own-sake until loop runs. |
| sre | done | Critical: `/api/health` hardcoded "healthy". Then failure screenshots, log schema, exclusion audit, wire PassiveHealthMonitor+TelegramNotifier. |
| migration | done | #1 Safe: restore `src/autonomedia/database/` as re-exports over `src/database/` (unblocks 15 callers, 5 test modules). #2 High: fix `core/database.py` SyntaxError, make it compat shim. #3 Safe-additive: `ideas` table, validation, `FOR UPDATE`, screenshots, log schema. |
| contrarian / economics / debt | failed | LLM provider 400 errors; unavailable |

## Synthesis

8 collection errors trace to one root cause: missing `src/autonomedia/database/` → 15 callers + 5 test modules import a non-existent path. Do not fix drifts in isolation. Smallest surface closing most:

1. Restore `src/autonomedia/database/` as re-exports (fixes imports/tests).
2. Make `core/database.py` a compat shim over `src.database.client` (no deletion yet).
3. Additive only after 1–2: `ideas` table, whitelist validation, `FOR UPDATE`, screenshots, log schema, real `/api/health`.
4. Minimal UX: Command Center + AI Review via `autonomedia/web/main.py` Jinja.

Doc drift (state.json M17 vs tree M20 vs ROADMAP M4) low-risk; fix last.

## Recommended first change

Restore `src/autonomedia/database/{__init__.py,client.py,schema.py}` as thin re-exports over `src/database/`; then `uv run pytest tests/ --collect-only` must show 0 collection errors.

# ponytail: single re-export shim, not a full DB rewrite; expand only if pytest still fails after import fix.
