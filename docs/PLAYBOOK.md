# AUTONOMEDIA — PLAYBOOK.md

# OPERATOR QUICKSTART — FIRST POST

Configuration lives in `.env` at the repo root. Copy the example once, then
fill in the tokens you use:

```bash
uv sync
cp .env.example .env
```

Run the first post end to end:

```bash
# 1. Create the database (default runtime/autonomedia.db)
just init-db

# 2. Create an idea; arguments are topic, content, comma/space-separated platforms
just create-idea "Boring automation wins" "Boring automation wins because it is inspectable." "mastodon"

# 3. Approve the idea for one platform (copy the idea id printed above)
just approve <idea-id> mastodon

# 4. Log in once; a headed browser opens and stores the session in
#    runtime/browser_profiles/<platform>
just login mastodon

# 5. Post the approved idea once, or let the scheduler pick it up
just post-one-shot <idea-id> mastodon
just run-scheduler

# Inspect the dashboard
just serve   # http://localhost:8000
```

Profile and token resolution (same for `just login`, `just post-one-shot`, and
the scheduler):

| Setting | Default | Override |
|---|---|---|
| Database | `runtime/autonomedia.db` | `AUTONOMEDIA_DB_PATH` |
| Profile root | `runtime/browser_profiles` | `BROWSER_DATA_DIR` |
| Platform profile | `<root>/<platform>` | `<PLATFORM>_BROWSER_DATA_DIR` |
| Platform token | none | `<PLATFORM>_AUTH_TOKEN` |

# DEVELOPMENT RULES

1. Build smallest working version first.
2. Prefer inspectability over cleverness.
3. Avoid abstraction until repeated pain appears.
4. Keep AI layer thin and strictly moderated.
5. Preserve platform isolation.
6. Always capture failures (Screenshots, Logs).
7. Prefer boring reliability.

---

# UX/UI RULES

1. **Extract Domains:** Do not cram all operations into a monolithic table or an infinite scrolling screen.
2. **Command Center is an Inbox:** The root view should only contain items that require human operator action (approvals, failed jobs, quick triage).
3. **One-Click Resolutions:** Design flows so that fixing a failure or approving a post takes exactly one click from the operational view.
4. **AI is a Workflow:** Do not treat AI review as a single HTML box. It requires diffs, traces, and platform-specific checks. Build it as a first-class subsystem.

---

# FIRST IMPLEMENTATION TARGET: IDEA FEATURE MVP

Our initial MVP for the "Idea" feature will focus on a single platform to ensure stability and rapid iteration.

Start with:
1. Mastodon (for Idea posting and scheduling)

Reasoning:
-   Easier automation surfaces and API interactions.
-   Faster iteration cycle for core "Idea" feature development.
-   Lower anti-bot hostility compared to other major platforms.

DO NOT start with other platforms (LinkedIn, X, Facebook, Bluesky) for the MVP to maintain focus and minimize complexity.


# COMMON FAILURE MODES

## Idea & Content Verification Requirements

-   **E2E Testing Mandate:** Every UI feature related to `Idea` management and its content rendering (e.g., scheduled posts, AI-generated variants) must have corresponding e2e tests before merge. This includes explicit test coverage for `Idea`-specific statuses (e.g., Pending AI Rewrite, Ready to Post, Published).
-   **Command Center Visibility:** The Command Center (operational view) must expose "Unqueue" or "Retry" actions for any `Idea`-related queued item (e.g., failed AI rewrites, stalled posts) to match operational expectations.
-   **Badge Coverage Completeness:** Test assertions for dashboard badges displaying `Idea` or post status must validate:
    +- All expected statuses display (no silent omission).
    +- Verified/unverified status renders correctly for each `Idea` post.
    +- Platform names are explicitly shown for each scheduled post, not inferred.

### Human-in-the-Loop Workflow (Idea-Specific)

-   **Retry**: Triggered on AI API/parsing errors during `Idea` content generation or platform API failures (System-level failure).
-   **Regenerate**: Triggered by user for poor quality/tone of AI-generated `Idea` variants (Human-level preference).
-   The differentiation is currently inferred from the trigger context, directly impacting the `Idea`'s workflow state.

## Fragile Selectors (for Idea UI/Platform Adapters)

Fix:
- accessibility selectors for Idea management UI.
- semantic targeting for platform interaction via adapters.
- avoid CSS chains in Playwright selectors for `Idea` related actions.


## Session Corruption (for Idea Posting)

Fix:
- isolated browser profiles for each platform used by `Idea` posting.
- backup profiles for quick recovery.
- avoid shared state across `Idea` posting operations for different platforms.


## AI Overreach (for Idea Rewriting)

Fix:
- deterministic orchestration of AI rewrite module for `Idea` content.
- AI only for transformations defined by `Idea`'s `AI Style Presets`.
- Strict adherence to `Whitelist Contact Truth Registry` for `Idea` content.


## Logging Blindness (for Idea Workflow)

Fix:
- structured logs for every step of the `Idea` lifecycle (creation, scheduling, rewriting, posting, analytics).
- screenshots at critical points of `Idea` posting workflow.
- detailed verification steps for `Idea` publication.

### Silent Platform Exclusion Logging (for Idea Posts)

Platforms excluded from `Idea` posting due to unhealthy status or missing verification must be logged explicitly with context. Include:
- platform name
- idea_id (or post_id)
- exclusion reason

This ensures auditability for platforms silently removed from `Idea` posting queues.

# WEB DEVELOPMENT WORKFLOW

## UI Framework Strategy & Development (Idea-Centric)

The dashboard is a static, dependency-free frontend over the JSON API. There is no
React build and no server-side template engine.

### 1. Design Phase:

-   **API first:** every dashboard action maps to a route under `src/autonomedia/web/routers/`.
    If the UI needs data, add or reuse a JSON endpoint rather than embedding state in HTML.
-   **No templating:** pages live in `frontend/public/index.html`; styles and rendering
    in `frontend/static/app.js`. `src/web/` templates are archived and must not be revived.

### 2. Implementation Phase:

-   **Routes:** create or extend the router for the domain (`ideas.py`, `health.py`);
    register it in `src/autonomedia/web/app.py`.
-   **Frontend:** update `frontend/public/index.html` sections and the matching
    `frontend/static/app.js` handlers. Fetch JSON; never duplicate backend status logic.
-   **Accessibility:** prefer role/label selectors in tests so e2e survives markup changes.

### 3. Testing Phase:

-   **API contract:** unit tests in `tests/unit/` using the FastAPI test client, including
    error paths.
-   **UI behavior:** Playwright e2e in `tests/e2e/use_cases/`, run with Chromium, asserting
    user-visible text and the requests the dashboard issues.
-   **Data binding:** verify the dashboard renders the status and post-history fields the
    API actually returns.

### 4. Integration Phase:

-   **Route registration:** one app (`src/autonomedia/web/app.py`), routers under it.
-   **Environment:** `autonomedia-serve` must start from a clean `uv sync` with defaults.

## Common Pitfalls (Idea-Centric UI Development)

### Wrong Entry Point
-   **Problem:** Adding routes to a second FastAPI app or to a script instead of the
    registered router set.
-   **Solution:** Integrate through `src/autonomedia/web/routers/` and `app.py`.

### Architecture Deviation
-   **Problem:** Reintroducing server-side templates or a JS build step for simple pages.
-   **Solution:** Keep the vanilla dashboard; add an API route instead of a template.

### Duplicate Routes
-   **Problem:** Creating duplicate `/api/ideas` endpoints with conflicting behavior.
-   **Solution:** One router per domain; extend the existing route.

### Missing Tests
-   **Problem:** `Idea` UI or API changes without corresponding tests.
-   **Solution:** Always write tests before/after changes, focusing on `Idea` lifecycle.


# FAILURE MODE: SILENT STUB EXECUTION (IDEA POSTING)
**Symptom:** Async workers complete with log entries but no real-world effect occurs (e.g., posts not published).

**Cause:** Implementation stubbed the dispatch logic—updating internal state (database) instead of external actions (API calls).

**Detection:**
- Audit logs show status changes but no corresponding platform API logs.
- E2E tests involving real publishing fail while unit tests pass.

**Mitigation:** Require every async queue processor to have a `dispatch_to_platform()` or similar function call before any `status = 'posted'` update.

---

# IMPORTANT ARCHITECTURAL WARNING

Do not accidentally build:
- Hootsuite clone
- LangChain maze
- autonomous swarm system
- recursive self-improving agent

Build:
- operationally reliable publishing infrastructure.

# DEVELOPMENT REVIEW RULES

If the review fails, the agent must abide by these rules when applying fixes:

1. **The Spec is Law:** You cannot change the `docs/specs/` or `docs/verifications/` files to make the tests pass. If the code cannot meet the spec, the code is wrong.

2. **Surgical Edits Only:** Do not rewrite entire files to fix a minor issue. Use the `edit` tool to specifically target the broken lines.

3. **Iron Law of Debugging:** If tests are failing, diagnose the root cause *before* changing code. Form a hypothesis, and test one hypothesis at a time.

4. **Run Tests After Every Fix:** You must run `just test` and verify the `exitCode` before deciding a revision is complete.
# VERIFICATION PROCEDURES (CURRENT)

Earlier milestone protocols (M18S5 and the React dashboard era) are history, not
instructions: the React app and `src/web/` templates were archived in INC-09. Use the
commands below.

```bash
# Full default suite (unit + AI)
uv run python -m pytest -q

# Integration on the real SQLite file facade
uv run python -m pytest tests/integration -q

# Browser e2e (needs Chromium: uv run playwright install chromium)
uv run python -m pytest tests/e2e/use_cases -q

# Static gate
just check

# Single-file and collect-only gates
just test-file tests/unit/test_scheduler_retry.py
just test-collect tests/unit/test_scheduler_retry.py
```

Historical artifacts live in `docs/archive/`, `_archive/`, and the plans under
`plans/`. Do not treat their file paths as live.

## Scope Gate

`just graph-scope-check 'src/,tests/,justfile'` runs `scripts/checks/scope_gate.py`,
which parses `git status --porcelain -z` and fails on any changed path outside the
declared allowlist. Declared entries ending in `/` are directory prefixes; other
entries must match a file exactly. Staged renames contribute both the old and the
new path, and untracked files are checked too. `.omp/graph/` and `.omp/worktrees/`
are ignored.

The previous implementation queried a Ladybug graph for `DECLARES`/`CALLS` edges
that the skeleton importer never created, and it mis-parsed staged renames. It could
not fail for the cases that mattered, so the graph is no longer part of the gate.
Declare every directory you will touch honestly; the gate is a tripwire, not a
proof.

## Mutation Baseline

`just mutate` runs mutmut 3 over `src/autonomedia/core/database.py` only, because
mutmut 3 skips FastAPI-decorated functions and constants-only modules. Baseline
recorded 2026-12-11: 155 killed, 21 without tests, 8 survived, remainder skipped.
There is no pass/fail threshold; the command is a smoke oracle. If a change touches
`database.py`, compare `mutmut results` against that baseline and explain any new
survivor rather than assuming green.

## State Plane and HITL Mode

`.omp/run_state.json` and `.omp/work_ledger.json` are the state plane. `run_state`
supports `ACTIVE` with `active_increment`, `active_worktree`, and lease fields, but
the INC-01..INC-17 run was human-in-the-loop: it stayed `IDLE` between increments
and every lease field remained null. Nothing in the runtime enforces a lease.
Until an increment actually exercises acquire/release, treat `run_state` as a
reporting record, not a lock, and do not schedule two writers against one worktree.
