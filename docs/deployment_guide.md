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
| Web UI + API | `just serve` (`autonomedia-serve`) |
| Operator CLI | `uv run autonomedia-ideas --help` |
| Recreate/upgrade schema | `just init-db` |
| Scheduler scaffold | `just run-scheduler` — compose-only; publishes nothing |
| E2E suite | `just test-e2e` |

## Environment

`.env.example` is the complete list:

- `AUTONOMEDIA_DB_PATH` (default `runtime/autonomedia.db`)
- `BROWSER_DATA_DIR` (default `runtime/browser_profiles`), plus optional per-platform
  `*_BROWSER_DATA_DIR` overrides
- `MASTODON_URL`, `LINKEDIN_URL`, `X_URL`
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (optional alerts)

No `DATABASE_URL`, no `REDIS_URL`, no AI provider key: nothing on the current code path reads
them (`tests/unit/test_operator_cli.py` asserts `.env.example` covers every variable the code
consumes).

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

## Not covered

Publishing to a platform is outside the current contract (M18, INV-1). Reintroducing it needs
a new milestone, a new spec, and an explicit credential/session design — see
`docs/archive/M18-closure.md`.
