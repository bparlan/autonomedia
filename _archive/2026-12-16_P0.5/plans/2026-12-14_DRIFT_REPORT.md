# Autonomedia Workbench — Design-to-Code Drift Report

- **Date:** 2026-12-14
- **Design:** `docs/design/WORKBENCH_REDESIGN.md`
- **Scope:** current `frontend/public/index.html`, `frontend/static/app.js`, `src/autonomedia/web/routers/{ideas,preview,brands}.py`, `src/autonomedia/core/database.py`, and `runtime/autonomedia.db`.
- **Runtime snapshot:** 28 ideas, 136 drafts, 0 approved drafts, 0 brands, 0 handles, 6 connections.
- **Method:** static audit plus read-only SQLite queries. No source code was changed.

## Overview

The CSS/rail phase of the redesign is present, but the interaction model still
diverges from the contract. The highest-impact gaps are the Ideas publishing
control (it can only approve an existing draft) and the 30-second table rebuild
(it destroys scroll position and focus). Brand-token resolution is implemented,
but the ledger is empty and the requested backfill would conflict with the
existing brand invariant unless it is operator-reviewed.

| ID | Finding | Type | Severity |
|---|---|---|---|
| F1 | Publishing column cannot add a target platform or generate its missing draft | Missing feature / model | High |
| F2 | “Dry-run preview” persists drafts; UUID-pasted preview panel remains | Logic shortcut / missing feature | High |
| F3 | 30 s full-surface refresh clears the queue before fetching | Logic shortcut | High |
| F4 | Brand page lacks the designed empty state and still uses prompts | Missing feature / shortcut | Medium |
| F5 | Brand backfill from existing data is blocked by INV-10 unless reviewed | Constraint conflict | Decision |
| F6 | `app.js` remains a monolith; Phase 4 render/module hardening is absent | Architectural divergence | Medium |
| F7 | Native dialogs and title-only disabled controls remain | Logic shortcut / a11y | Medium |

## Missing Features

### F1 — The Publishing column is approval-only, not target management

`platformPublishToggle` renders one checkbox per platform, but disables it
whenever an existing draft is absent (`frontend/static/app.js:487-508`, notably
`input.disabled = !draft`). An untargeted platform never has a draft, so it is
always disabled. The `targeted` flag only changes a CSS class and title; it does
not make the control actionable.

The backend confirms the same model: it rejects a platform not already in
`ideas.platforms` (`src/autonomedia/core/database.py:629-631`) and then rejects
a targeted platform with no draft (`:638`). The publish route only toggles that
existing state (`src/autonomedia/web/routers/ideas.py:146-170`). No code path
appends a platform to `ideas.platforms`.

The design expects the queue to show coverage and to offer **Generate drafts**
for selected platforms, using the existing preview endpoint
(`docs/design/WORKBENCH_REDESIGN.md:318,328`). The current UI instead requires
typing an idea UUID into a separate panel (`frontend/public/index.html:106-123`).
`ensure_draft` can generate a draft for any platform
(`src/autonomedia/web/routers/preview.py:56`), but it does not add that platform
to the idea’s target list, so the publish gate still rejects the result.

**Impact:** the operator cannot use the Publishing column to manage an idea.
Clicking is impossible for untargeted platforms, and a target add requires a
different workflow that does not exist.

### F2 — The preview is not a dry run, and the old panel is still the entry point

The endpoint returns `"dry_run": True` (`src/autonomedia/web/routers/preview.py:70`)
while calling `ensure_draft` (`:56`), which stores a new `contents` row through
`save_content` (`src/autonomedia/content/drafts.py`). The UI labels the action
“Preview Drafts (Dry Run)” and “nothing posted online”
(`frontend/public/index.html:106,123,125`). The design explicitly says that
label is false and must become **Generate drafts** with an explanation that the
first draft is stored (`docs/design/WORKBENCH_REDESIGN.md:505-507`). Phase 2 also
requires creation to be a dialog, not a permanent panel (`:311`); the permanent
create and preview panels remain.

**Impact:** the operator is told an action is read-only when it mutates the
draft store. The panel also cannot be used from the queue without copying an
idea UUID.

### F4 — Brand setup does not match the designed first-run state

The brand page still has a permanent add form (`frontend/public/index.html:253-267`)
and an empty table row that says only “No brands yet. Add one above.”
(`frontend/static/app.js:1554-1560`). The design requires an empty state that
explains `{{brand:key}}`, why unresolved tokens matter, and a primary
`Add first brand` action, with add/edit in a dialog
(`docs/design/WORKBENCH_REDESIGN.md:357-370`). Rename still uses
`window.prompt` (`frontend/static/app.js:1505`), which the design explicitly
rejects (`:364`).

**Impact:** first-run brand setup looks unfinished and gives no explanation of
the token contract the rest of the system depends on.

## Incomplete Models

### F5 — The brand ledger exists, but there is no reviewed seeding path

The runtime database has 0 `brands` and 0 `brand_handles` rows. The existing
ideas contain 13 unique structured mention handles plus link URLs, but no
`{{brand:key}}` tokens in either `ideas.base_content` or `contents.body`.

This is not automatic drift: the design expected 0 brands as a first-run state
(`docs/design/WORKBENCH_REDESIGN.md:49`), and resolution itself is implemented
(`src/autonomedia/content/brands.py`). However, the requested backfill conflicts
with the contract:

- **INV-10:** handles come only from `brands`/`brand_handles`; no code path
  detects handles from free text (`docs/SPEC.md:88-91`).
- Automatic handle detection, profile-URL verification, and network checks when
  a brand is marked fresh are explicitly out of scope; the ledger is
  operator-maintained (`docs/SPEC.md:118-119`).

A spec-safe backfill is therefore a **one-off, operator-reviewed import**: extract
candidates from structured `mentions`/`link_url`, show them for confirmation,
then create brands and handles through the existing APIs. Auto-seeding rows
directly from mentions would be a new, weaker identity model and needs an
explicit spec decision. Web research can inform the proposed handles, but the
result must be operator-entered data, not runtime detection.

**Decision needed:** whether to build that reviewed importer, defer it, or
keep the ledger fully manual.

## Logic Shortcuts

### F3 — The 30-second refresh rebuilds the queue and loses operator context

The boot timer calls `updateHealth`, `loadConnections`, and
`refreshIdeaSurface` every 30 s (`frontend/static/app.js:1664-1667`).
`loadIdeas` executes `tbody.innerHTML = ''` before awaiting the request
(`:839-841`), so the table collapses to zero height during every poll; other
render paths clear the same table (`:942,1541`). There is no document-visibility
guard and no “pause while an input, textarea, select, or dialog has focus” guard.

The design calls this out as the main refresh defect
(`docs/design/WORKBENCH_REDESIGN.md:79,88`), requires event-driven refresh, a
60 s visible-only health cadence, and no ideas polling while editing
(`:443-449`), and makes row patching/removal of the 30 s rebuild part of Phase 4
(`:551-552`).

**Impact:** scroll position resets, open-row context can jump, and the table
visibly flickers. This matches the reported “screen glitches for a split second”
symptom.

### F7 — Native dialogs and title-only disabled states remain

`app.js` still uses `alert()`, `window.confirm()`, and `window.prompt()` in
error and action paths (for example `:204,278,341,695,737,1282,1410,1505,1730`).
The design requires one native `<dialog>` controller for create, edit, confirm,
and destructive actions (`docs/design/WORKBENCH_REDESIGN.md:82,234-239,456`).
The publishing checkbox is disabled with only a `title` explanation
(`frontend/static/app.js:496-508`); the design says not to disable a control
without adjacent explanatory text (`:239`).

**Impact:** blocking browser dialogs and inaccessible disabled controls remain
outside the target interaction contract.

## Architectural Divergence

### F6 — The frontend is still a single 1,798-line script

The design’s target tree separates `js/dom.js`, `js/views/*.js`, `js/dialogs.js`,
and `app.js` as boot/nav/polling only
(`docs/design/WORKBENCH_REDESIGN.md:147-158`). The actual frontend is still
`frontend/static/app.js` at 1,798 lines, containing renderers, API calls,
polling, dialogs, and view logic. Phase 4 explicitly requires module hardening
and removing the row `innerHTML` rebuilds (`:548-553`). The permanent create and
preview panels are also still inline in `index.html` rather than dialogs.

**Impact:** the behavior fixes above (target management, keyed refresh, dialog
focus) have no clean ownership boundary, so patching them in place will increase
the monolith unless a small module boundary is introduced first.

## Summary

- **Most urgent:** F1 prevents platform management from the Ideas page; F3
  causes the visible refresh/scroll glitch.
- **Correctness issue:** F2’s “dry run” label is false because the endpoint
  writes drafts.
- **First-run gap:** F4’s empty state and prompts do not match the design.
- **Spec decision:** F5 cannot be solved by automatic extrapolation without
  violating INV-10. A reviewed importer is the only spec-safe path.
- **Structural gap:** F6 means Phase 4 is still open; it should be scoped
  separately from the immediate bug fixes.

No source files were modified by this audit. Clarification is needed on the
publishing semantics, refresh policy, brand seeding, and whether Phase 4 module
extraction is in scope before implementation begins.
