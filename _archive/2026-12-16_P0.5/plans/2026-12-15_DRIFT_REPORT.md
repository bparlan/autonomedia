# Workbench Redesign Drift Report

Date: 2026-12-15
Scope: `docs/design/WORKBENCH_REDESIGN.md` (2026-12-14) vs `frontend/public/index.html`, `app.css`, `app.js`, and their API routers.
Method: static inspection; no browser run. The design says "phase 1 implemented; phases 2–4 pending" (`:3`), so pending work is **PENDING**, not a defect. Only contradictions of phase 1, or a shipped but different model, are drift. Since the 2026-12-14 report, F1 (Publishing adds targets/generates), F3 (60 s health-only refresh), F4 (brand empty state) and F7 (shared action dialogs) are fixed; F2 and F6 remain.

## Verdict

Phase 1 is incomplete: Gruvbox is vendored but never activated; the live shell is **Midnight Pulse** (`app.css:1-28`). Phase 2 is partial: the create dialog still contains the UUID preview form, and the queue lacks the specified columns, one-open detail, and actions. Phase 3 surfaces keep the old table-centric layout. Vendor CSS, custom tokens, and ad-hoc CSS compete rather than form one system.

Severity: **High** = contradicts phase 1 or breaks an operator path; **Medium** = partial model/accessibility gap; **Low** = naming/documentation.

## Architectural divergence

### D1 — Theme asset is vendored but not used (High)

Design: load `theme-gruvbox/gruvbox-dark-medium.css` before app CSS and set `data-webtui-theme="gruvbox-dark-medium"` on `<html>` (`:124-130`). Actual: `index.html:8-22` loads WebTUI and `app.css`, but not the theme; `<html>` has no attribute, though `theme-gruvbox/gruvbox.css` exists. `app.css:1-28` defines **Midnight Pulse** (`--bg:#000000`, `--accent:#00ffff`), not the approved palette (`#282828`, `#fe8019`, `#b8bb26`). The approved contrast system is absent, so every tokenized component renders the wrong theme. Fix: wire the theme/attribute and map tokens, or formally replace the design and re-audit contrast.

### D2 — Cascade layers are bypassed (High)

Design: `@layer base, components, utilities, app;`, theme before app CSS (`:127-128`). Actual: the vendor declares `@layer base, components, utils, app;` (`layers.css:1`), but `app.css` is entirely unlayered from `:root` (`app.css:1`). Unlayered CSS outranks layered vendor CSS, so app rules win by accident, not by the declared contract. WebTUI rules are partially neutralized and overrides are order-dependent. Fix: put `app.css` in `@layer app` and align `utils`/`utilities`, or remove WebTUI and own the primitives; a half-layer is worse than either.

### D3 — Page headings are styled as section labels (High)

Design: page title 20 px, labels 11 px uppercase, body 14 px (`:199-209`). Actual: the only `h1` is the rail brand (`index.html:31`); every view title is `h2` (`index.html:77,235,301,362`) at `0.95rem`, uppercase, with a bottom border (`app.css:197-205`) — a section divider, not a page title. Draft-card titles are `h5` at `0.85rem` (`app.js:734`, `app.css:615`); detail headings are `h4`/`h5` at `0.85rem` muted (`app.css:526`). Table headers are `0.9rem` bold, no uppercase/tracking (`app.css:338,347`). The scale is compressed and inverted; page identity disappears, which matches the reported symptom. Fix: one 20 px page heading, 14–16 px sections, 13 px cards, 11 px uppercase only for labels/`th`.

### D4 — Table model remains the old spreadsheet (High)

- Design Ideas: 7 columns — disclosure, Idea, coverage, drafts, state, updated, actions (`:315-322`). Actual: 6 columns — Topic, Type, Publishing, Drafts, Status, Updated (`index.html:217-222`; `app.js:1119`). No disclosure, coverage marker, or actions; `Type` takes a data column, and `Publishing` is a six-toggle matrix.
- Design Contents: Idea, Platform, Spec, Status, Chars, Warnings, Updated with an expanded body (`:347-353`). Actual: Topic, Platform, Status, Draft, Spec, Actions (`index.html:268-273`); body is a 44% column (`app.css:351-357`), chars/warnings as a badge (`app.js:1200-1214`); no expanded row.
- Design Scheduler: Idea, Platform, Gate (first reason + `+N`), Next due, Draft, Actions; no 9-column table or 32 rem draft (`:398-402`). Actual: 9 columns including Spec, State, Last published, Blocked because (`index.html:400-408`), draft capped at 32 rem (`app.css:523`); extra blockers only in `title` (`app.js:1454-1456`).
- Consequence: the queue is still a spreadsheet. The `Publishing` matrix is richer than the design's `3/4` coverage, but it was never reconciled with the spec.

### D5 — Shared dialog controller exists but primary dialogs bypass it (Medium; phase 1 claim)

Phase 1 requires a dialog controller with initial/return focus (`:525`, `:456-460`). `ui.js` now provides `confirmAction`/`promptAction`/`noticeAction` with saved return focus and is used across the app. But `idea-dialog` and `brand-dialog` still call `showModal()`/`close()` directly (`app.js:2007-2018`, `1609-1649`); both set initial focus, but return focus relies on native behavior. Controller adoption is partial.

## Missing features (design says required)

- **M1 — Ideas queue defaults and counts.** Design: header counts (`28 need review · 136 drafts · 0 approved`), default `status=needs_review`, `updated_at DESC` (`:309-314`). Actual: header is only `<h2>Ideas</h2>` plus `New idea` (`index.html:76-79`); filter defaults to all statuses (`index.html:190`); query has no sort (`app.js:1014-1023`); backend orders `created_at DESC` (`database.py:483`). **High.**
- **M2 — Draft cards lack the specified evidence.** Design cards show platform, spec, status, chars/limit, warning count (`:323-330`). Actual cards show platform/spec/status and facts only (`app.js:728-774`); no chars, no limit, no warnings. Empty state tells the operator to run `autonomedia-ideas generate` (`app.js:829`). **High.**
- **M3 — No row-level Edit.** Design: `Generate drafts` for selected platforms and `Edit` opens a draft editor (`:328-330`). Actual: generation is covered by the Publishing toggle (`app.js:890-906`); there is no batch generate and no row-level Edit (Contents only, `app.js:1228-1234`). **Medium.**
- **M4 — Bulk approve has no confirmation.** Design: confirm dialog names skipped operator-edited rows (`:326-327`, `:458-459`). Actual: `POST /approve-drafts` executes immediately, then reports skipped rows in an inline note (`app.js:843-859`). **High.**
- **M5 — Post-create focus path is absent.** Design: close dialog, reload, expand new row, focus row toggle (`:333-334`, `:422`). Actual: `createIdea` leaves the dialog open, writes hidden `idea-id-input`/`policy-idea-id`, opens `drafts-details`, then reloads (`app.js:310-316`). **High.**
- **M6 — Keyboard model is absent.** Design: `n`, `/`, `j`/`k`, `Enter`, `Esc`, `g i`… (`:465-477`). Actual: keydown handles only Escape for the mobile nav (`app.js:2070-2071`). **Medium.**
- **M7 — Contents detail model is missing.** Design: expanded row, 72 ch body, Chars/Warnings/Updated, actions in detail (`:347-355`). Actual: inline 44% body, six columns, actions in the row (`index.html:268-273`, `app.js:1225-1261`). **High.**
- **M8 — Scheduler gate model is missing.** Design: first reason + `+N`, expanded list (`:398-402`). Actual: full reason in a 9-column cell; extra reasons only in `title` (`app.js:1452-1456`), inaccessible on touch and keyboard. **High.**

## Incomplete models

- **I1 — Multiple idea details can be open.** `expandedIdeas` is a `Set` (`app.js:1026`); the row handler toggles one detail and never closes siblings (`app.js:1077-1083`). Design: one open at a time (`:323`). Consequence: queue scannability and focus discipline are lost.
- **I2 — The old UUID preview form remains inside the create dialog.** The dialog still contains `Generate drafts for an existing idea`, an `Idea ID` field, and a second platform picker (`index.html:126-153`). Design: remove the duplicate UUID/preview panel (`:78`, `:532`). Consequence: two creation paths, a clipboard step, and a second source of target-platform state.
- **I3 — "Updated" is not a real idea timestamp.** It is derived from the latest draft or creation (`app.js:1105`); the backend has no `updated_at` idea sort (`database.py:483`). Design assumes an updated-based queue. Either add the field or stop presenting it as recency.
- **I4 — Scheduler "Queue" counts rows, not approved contents.** `sched-queue-count` is `schedulerRows.length` (`app.js:1377`), i.e. schedule rows, while the label says "active approved contents" (`index.html:369`). A content that is retired/paused still contributes to the row count. Label and model need reconciliation.

## Logic shortcuts

- **L1 — Extra blockers are hover-only.** `blockedCell.title = entry.blocks.join('\n')` (`app.js:1455`) hides all but the first reason behind a tooltip. This is not keyboard- or touch-accessible, and the design explicitly wants an expanded list. **High.**
- **L2 — Create validation still writes to a technical output pane.** Errors are inline (`app.js:279-289`), but success replaces a JSON `<pre>` with the full API response (`app.js:310`). Design says success updates the row/status and announces via live region, not a technical dump (`:461-463`). **Medium.**
- **L3 — "Versions" is a tooltip/JSON surface, not the specified nested table.** `toggleVariants` swaps the draft body for a version dump (`app.js:1727-1754`), not a nested table (`:351-352`). **Medium.**

## API and documentation drift

- **A1 — Versions route name differs.** Design: `GET /api/contents/{id}/versions` (`:495`). Actual: `GET /api/contents/{idea_id}/{platform}/variants` (`contents.py:88`); UI calls `/variants` (`app.js:1737`). Runtime is consistent; the design/API contract is not. Rename one side deliberately.
- **A2 — Per-platform draft generation is undocumented.** The Ideas `Publishing` toggle calls `POST /api/ideas/{id}/platforms/{platform}/draft` (`app.js:889`; route `ideas.py:160`), an endpoint absent from the design's API table (`:485-499`). The design's `3/4` coverage model assumed this interaction did not exist.


