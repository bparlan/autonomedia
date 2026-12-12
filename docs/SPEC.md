# AUTONOMEDIA — SPEC.md

The current functional contract. It supersedes SPEC v1 (`_archive/legacy/docs/SPEC-v1.md`,
the M0–M19 era: rewrite pipeline, publishing scheduler, Postgres/Redis, React dashboard —
all retired).

Per-milestone contracts live in `docs/milestones/`, technical specs in `docs/specs/`,
verification contracts in `docs/verifications/`. This file states what the system is, and
what it must not become.

## Purpose

A local-first authoring workspace for a solo creator: capture ideas, render per-platform
drafts deterministically, edit them in a local rail UI, and observe connection health.

Publishing is **not** part of this contract.

## Capabilities (shipped, `0.11.0`)

| Capability | Surface |
|---|---|
| Capture and list ideas | `POST /api/ideas`, `GET /api/ideas`, `GET /api/ideas/{id}/posts` |
| Approve an idea for a platform | `POST /api/ideas/{id}/approve` |
| Render a draft for review | `POST /api/ideas/{id}/preview` |
| Read and edit the contents matrix | `GET /api/contents`, `PUT /api/contents/{idea_id}/{platform}` |
| Connection health per platform | `GET /api/connections` — `green` / `expired` / `uninitialized` / `unknown`, derived from `connections` + `session.json`, no browser launch |
| System health | `GET /api/health` — version, database and section status, no browser launch |
| Operator UI | `frontend/public/index.html` + `frontend/static/app.js` (vanilla, no build step) |
| Operator CLI | `just init-db`, `just connect`, `just revoke`, `just serve`, `just run-scheduler` |

Draft rendering is deterministic: the saved template plus the idea's fields produce the same
bytes every time. The `ai/` adapters are stubs; nothing on the draft path imports a provider
client or performs network I/O.

## Invariants

These are requirements, not descriptions; each has a test (see `docs/archive/M18-closure.md`).

- **INV-1 — No publish path.** No code submits content to a platform: no submit/click path in
  `src/autonomedia/platforms/`, no `post_history` table, no timed dispatch that writes remotely.
- **INV-2 — Credentials are profile-only.** Secrets live in the browser profile; no credential
  file is produced or read.
- **INV-3 — Drafts are deterministic.** Same inputs, same output; no model call, no sampling.
- **INV-4 — Health is side-effect free.** `GET /api/health` and `GET /api/connections` never
  launch a browser.
- **INV-5 — One version source.** `src/autonomedia/__init__.py:__version__`.

## Runtime planes

- **Data plane** — one SQLite file (`runtime/autonomedia.db`, override `AUTONOMEDIA_DB_PATH`),
  owned by `src/autonomedia/core/database.py`; idempotent migrations in `init_db`. Schema:
  `docs/DATA.md`.
- **Session plane** — one Chromium profile per platform under `runtime/browser_profiles/<slug>/`
  holding `session.json` (`handle`, `verified_at`, `viewport`, `user_agent`; no secrets).
  `src/autonomedia/browser/session.py` is the reader.
- **Contents plane** — ideas, per-platform drafts and their edits; the matrix behind
  `/api/contents`.
- **UI plane** — the FastAPI app (`src/autonomedia/web/app.py`) serves `/api/*` and the rail.

## Non-goals

- Publishing, scheduling dispatch, retry/queue semantics on a remote surface.
- LLM rewriting, presets, moderation calls (retired in INC-18; the `ai/` layer is a stub).
- Multi-user operation, RBAC, remote database, broker, container deployment.
- Analytics on published performance (nothing is published).

## Pointers

`README.md` (product view) · `docs/FRAMEWORK.md` (stack rules) · `docs/DATA.md` (schema) ·
`docs/PLAYBOOK.md` (operator + failure modes) · `docs/WORKFLOW.md` (process) ·
`docs/ROADMAP.md` (phases).
