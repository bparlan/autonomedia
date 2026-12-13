# AUTONOMEDIA — SPEC.md

The current functional contract. It supersedes SPEC v1 (`_archive/legacy/docs/SPEC-v1.md`,
the M0–M18 era: rewrite pipeline, publishing scheduler, Postgres/Redis, React dashboard —
all retired).

Per-milestone contracts live in `docs/milestones/`, technical specs in `docs/specs/`,
verification contracts in `docs/verifications/`. This file states what the system is, and
what it must not become.

## Purpose

A local-first authoring workspace for a solo creator: capture ideas, turn them into per-platform
drafts with a local model, edit them in a local rail UI, observe connection health, and — when
the operator explicitly asks — publish one approved draft on Mastodon.

Autonomous publishing is **not** part of this contract. Nothing posts on a timer.

## Capabilities (shipped, `0.14.0`)

| Capability | Surface |
|---|---|
| Capture and list ideas | `POST /api/ideas`, `GET /api/ideas`, `GET /api/ideas/{id}/posts` |
| Approve an idea for a platform | `POST /api/ideas/{id}/approve` (sets `approved_at`; editing a stored draft revokes it) |
| Render a draft for review | `POST /api/ideas/{id}/preview` — rewrites through FreeLLMAPI on first use, then returns the stored row with its `provider` and `model` |
| Read and edit the contents matrix | `GET /api/contents`, `PUT /api/contents/{idea_id}/{platform}` |
| Approve, pause or resume one stored draft | `POST /api/contents/{content_id}/approve`, `/pause`, `/resume` — rows are approved one at a time; an edit revokes every earlier approval for that idea/platform |
| Import an exported idea CSV | `uv run autonomedia-ideas import <csv> --batch <id> [--dry-run]` — derives platform sets, links, hashtags and mentions; re-imports change nothing |
| Generate missing drafts | `uv run autonomedia-ideas generate [--dry-run]` — writes one row per missing idea/platform with the model or the verbatim template; existing rows are never replaced |
| Compose a draft into a composer | scheduler loop, `just compose-one-shot`, or `POST /api/ideas/{id}/compose/{platform}` — types only, never submits |
| Check a composer without posting | `POST /api/ideas/{id}/compose/{platform}` types the stored draft, reads the box back and screenshots it; `GET /api/ideas/{id}/compose/{platform}/evidence.png` serves that screenshot |
| Publish one approved draft | `POST /api/ideas/{id}/publish` -> `202`, Mastodon only, `PUBLISH_ENABLED` |
| Connection health per platform | `GET /api/connections` — `green` / `expired` / `uninitialized` / `unknown`, derived from `connections` + `session.json`, no browser launch |
| System health | `GET /api/health` — version, database and section status, no browser launch |
| Operator UI | `frontend/public/index.html` + `frontend/static/app.js` (vanilla, no build step) |
| Operator CLI | `just init-db`, `just connect`, `just revoke`, `just serve`, `just run-scheduler` |

Draft text is model-written once per idea/platform: `ai/freellmapi` sends the idea to the local
gateway, `content/render.py` applies the platform's formatting rules, and the result is stored in
`contents`. Preview, compose and publish then read that stored row, so the reviewed text and the
typed text are the same bytes. `AUTONOMEDIA_LLM=off` skips the model and renders the idea verbatim.

## Invariants

These are requirements, not descriptions; each has a test (M18 in
`docs/archive/M18-closure.md`, M19 in `tests/unit/test_publish_*.py` and
`tests/e2e/test_publish.py`).

- **INV-1 — No autonomous publish.** Nothing posts on a timer. The scheduler and every
  `PlatformHandler` compose only; the single publish click lives in
  `src/autonomedia/publish/publish.py`, is reachable only through
  `POST /api/ideas/{id}/publish`, and requires `PUBLISH_ENABLED=true`.
- **INV-2 — Credentials are profile-only.** Secrets live in the browser profile; no credential
  file is produced or read.
- **INV-3 — Drafts are written once and stored.** The model runs only at the first render for an
  idea/platform and never in the compose or publish path; preview, compose and publish read the
  same `contents` row, so the composer receives exactly what was reviewed. `AUTONOMEDIA_LLM=off`
  renders the idea verbatim with no network call.
- **INV-4 — Health is side-effect free.** `GET /api/health` and `GET /api/connections` never
  launch a browser.
- **INV-5 — One version source.** `src/autonomedia/__init__.py:__version__`.
- **INV-6 — One click, one attempt, one outcome.** A publish claim is atomic; the attempt row
  is written before the browser launches; a partial unique index rejects a second `published`
  row for the same idea/platform; `published` requires a permalink or timeline proof, otherwise
  the outcome is `needs_review` and no retry happens.
- **INV-7 — Publish is outside the compose retry budget.** No publish path increments
  `attempt_count` or trips `MAX_ATTEMPTS`.
- **INV-8 — Approval binds to the approved text.** Replacing an already-stored draft
  returns the idea to `pending_rewrite` and clears `approved_at`; the publish gate
  refuses until the operator approves the new text. Creating the first draft does not
  revoke approval.

## Runtime planes

- **Data plane** — one SQLite file (`runtime/autonomedia.db`, override `AUTONOMEDIA_DB_PATH`),
  owned by `src/autonomedia/core/database.py`; idempotent migrations in `init_db`. Schema:
  `docs/DATA.md`.
- **Session plane** — one Chromium profile per platform under `runtime/browser_profiles/<slug>/`
  holding `session.json` (`handle`, `verified_at`, `viewport`, `user_agent`; no secrets).
  `src/autonomedia/browser/session.py` is the reader.
- **Contents plane** — ideas, per-platform drafts and their edits; the matrix behind
  `/api/contents`.
- **Publish plane** — one operator-triggered run in `src/autonomedia/publish/`: gate, atomic
  claim, attempt row, one click, proof and finalize. Mastodon is the only publishable platform.
- **UI plane** — the FastAPI app (`src/autonomedia/web/app.py`) serves `/api/*` and the rail.

## Non-goals

- Autonomous publish scheduling, automatic retries, queue semantics for remote surfaces.
- Publishing to LinkedIn or X (compose-only in `0.12.0`).
- LLM rewriting, presets, moderation calls (retired in INC-18; the `ai/` layer is a stub).
- Multi-user operation, RBAC, remote database, broker, container deployment.
- Analytics on published performance.

## Pointers

`README.md` (product view) · `docs/FRAMEWORK.md` (stack rules) · `docs/DATA.md` (schema) ·
`docs/PLAYBOOK.md` (operator + failure modes) · `docs/WORKFLOW.md` (process) ·
`docs/ROADMAP.md` (phases).
