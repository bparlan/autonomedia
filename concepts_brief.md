# concepts_brief - INC-18 rail + contents
7 lenses. Locked: 2 specs | merged Contents matrix | profile-only creds | OpenRouter adapter.

## Reality
- rewrites are fake: `ai/rewrites.py:33` slices strings, 0 `openrouter` hits, `gemini.py:102` invents a body -> 600 rewrites = $0.00.
- `platform_health:117` is fed only by dormant `monitor.py`/`worker.py:189` -> dots would lie.
- 6 platforms share one profile dir (`platform/__init__.py:181`) -> cookies collide.
- version in 5 places, all different; `__init__.py` empty.

## Do first
1. `schema_version` + `init_db` on startup (`serve` skips it; `INIT_SCHEMA:90` != `_migrate_schema:541`).
2. `connections(platform PK, profile_path, status, last_check)` replaces `platform_health`/`is_paused`; dots = DB reads, never probes (ban risk).
3. `<slug>/session.json {handle, verified_at}`; green = fresh evidence and success > failure.
4. One version source -> pyproject dynamic, `/api/health` + version (now 503 -> "HTTP 500"), `just bump` + CHANGELOG stub.
5. Delete `gemini.py`.

## Shape
A: 240 px rail, `height:100vh`, right pane scrolls: version | Connected | db/runtime/tests/src | dots | nav | theme; `--radius:0` + literal-radius test; inline head theme script.
B: connections -> adapter (`rewriting/base.py`) -> `contents(idea_id, platform, spec_id, provider, model, UNIQUE)` + `post_history.content_id` -> matrix; rewrite = `create_task` + semaphore + `rewrite_jobs` (202+poll), never inline.

## Verdicts
contrary: 3x oversized, keep approve gate. cost: $0.06/100 ideas, 12x on retry. ux: `setApproval→loadIdeas()` loses focus (`app.js:137`). migration: mechanism risky. sre: `tests`=`is_dir()`, always green. debt: delete `health.jsx`, dup `api/router.py`, `planner.py:27`. catalyst: `spec_id` per cell; `capabilities()` kills the 3-handler hardcode.

ponytail: one Contents route, no history until 2nd provider.

## Safety (locked)
compose only: type at human speed, never submit. Never automate login. Health = local evidence, no probes. Deterministic drafts; `gemini.py` deleted.
