# Deployment Guide

Autonomedia runs on one machine from a checkout. There is no server database, no broker, no
container image, and no secret the code reads at startup.

## Requirements

- Python 3.12+ (`requires-python = ">=3.12"`)
- `uv` (the only supported package manager)
- Chromium for Playwright: `uv run playwright install chromium`

## Install

```bash
git clone <repo> autonomedia && cd autonomedia
uv sync
uv run playwright install chromium
cp .env.example .env        # paths and URLs only; no secrets required
just init-db                # idempotent schema creation
```

## Run

| Task | Command |
|---|---|
| Dashboard + API + scheduler (one process) | `just start` (`autonomedia`); a second copy exits naming the running one |
| Start at login (macOS) | `just install-agent`; `just agent-status`; `just uninstall-agent` |
| Operator CLI | `uv run autonomedia-ideas --help` |
| Recreate/upgrade schema | `just init-db` (also runs on every start) |
| Scheduler only, headless | `just run-scheduler`; mode is the `scheduler_mode` setting (`off\|dry\|live`); refused while `start` runs |
| E2E suite | `just test-e2e` |

## Environment

`.env.example` is the complete list. Groups:

- Storage: `AUTONOMEDIA_DB_PATH`, `BROWSER_DATA_DIR`, optional `*_BROWSER_DATA_DIR` overrides
- Compose and brands: `COMPOSE_HOLD_SECONDS`, `BRAND_STALE_DAYS`
- Draft rewrite: `AUTONOMEDIA_LLM`, `FREELLMAPI_BASE_URL`, `FREELLMAPI_API_KEY`,
  `FREELLMAPI_MODEL`, `FREELLMAPI_REASONING_EFFORT`
- Publish: `PUBLISH_ENABLED`, `PUBLISH_PLATFORMS`, `PUBLISH_MIN_INTERVAL_SECONDS`
- Scheduler: `SCHEDULER_MODE`, `SCHED_TICK_SECONDS`, `SCHED_MIN_GAP_MINUTES`,
  `SCHED_GLOBAL_GAP_MINUTES`, `SCHED_LINK_WINDOW_HOURS`, `SCHED_SOFT_POOL`,
  `SCHED_MAX_INTERVAL_DAYS`, `SCHED_PLATFORM_CAPS`
- Platform URLs: `MASTODON_URL`, `LINKEDIN_URL`, `X_URL`
- Alerts: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`

No `DATABASE_URL`, no `REDIS_URL`. `tests/unit/test_operator_cli.py` asserts
`.env.example` covers every variable the code consumes.

## Files and state

- `runtime/` — SQLite database, one Chromium profile per platform (`session.json`), tmp
- `storage/` — logs, screenshots, exports (gitignored)
- `.env` — gitignored; never commit it

## Verify an install

```bash
just check
uv run python -m pytest -q
curl -s localhost:8000/api/health
```

`/api/health` reports the version and section health without launching a browser. If it
responds, the data plane and the UI plane are wired correctly.

## Upgrades

`git pull`, `uv sync`, `just init-db`. Migrations are idempotent `ALTER TABLE` / rebuild steps
inside `init_db` — see `docs/DATA.md`.

## Publish scope

All six platforms can compose a draft. Live publish is bounded and
operator-gated: `PUBLISH_ENABLED=true` plus the platform in `PUBLISH_PLATFORMS`
(default `mastodon`), one click per attempt, with a minimum interval. Adding a
platform to that list requires its composer, click target and permalink proven
by a supervised real post first — see `docs/archive/M19-closure.md` and
`docs/archive/M24-closure.md`.
