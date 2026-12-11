---
type: plan
title: "Autonomedia Recovery & Continuation — Phased Reassembly Plan"
status: finalized
created_date: "2026-11-26"
source: "devcode/autonomedia-snapshot recovery session"
milestone: M20
author: "pi"
---

# Autonomedia Recovery & Continuation — Phased Reassembly Plan

## 1. Purpose

Recover `/Users/bparlan/devcode/autonomedia-snapshot/` after the folder/worktree "disappeared" during an OMP/orca session that got stuck, with worktree mismatch on new omp and apparent loss of project files.

**Recovery directive applied (user):** focus on `/Users/bparlan/devcode/autonomedia-snapshot/`, restore → re-register → move. Make sure the project is there and safe. Regardless of what happened, its OG files and copy should stay there.

**Continuation directive (user):** put the project back together and make it continue developing via the most agentic-friendly phased method; establish dashboard + consistency; use existing plans.

## 2. Verified Current State

| Check | Detail |
|---|---|
| Snapshot path | `/Users/bparlan/devcode/autonomedia-snapshot/` |
| Repo root | `/Users/bparlan/devcode/autonomedia/` (main worktree) |
| Worktree branch/HEAD | `bparlan/autonomedia` @ `b4f01db25a4796cad218f4cdeb91e939821c8206` |
| Main worktree HEAD | `b4f01db25a4796cad218f4cdeb91e939821c8206` |
| Worktree admin gitdir | `/Users/bparlan/devcode/autonomedia/.git/worktrees/90494-b573d8be-f5c9-4f32-abae-31c7ef41f5cc` |
| Admin → WT mapping | `/Users/bparlan/devcode/autonomedia-snapshot/.git` |
| `git worktree list` | `/Users/bparlan/devcode/autonomedia` [main]; `/Users/bparlan/devcode/autonomedia-snapshot` [bparlan/autonomedia] — clean, no `prunable` |
| Backup | `/tmp/autonomedia-snapshot-backup/` |
| Pending changes in snapshot WT | 93 (`git status --porcelain`) |
| Last session action | `uv run uvicorn src.autonomedia.web.app:app --reload --port 8000` |
| Server status now | stopped; port 8000 free |

## 3. Finalized Phased Method

### Phase 1 — Audit & Ground
1. Walk repo; classify files vs the 3-layer pattern.
2. Run `python scripts/checks/check_directory_structure.py` (repo root = snapshot worktree).
3. Emit compliance report (via `scripts/checks/compliance_reporting.py`) → `storage/data/`.
4. Deliverable: full file inventory + violation list. **No destructive edits yet.**
5. Success: complete inventory obtained; violations identifiable before any edit.

### Phase 2 — Restore & Stabilize
1. `git restore --source HEAD -- .` from `/Users/bparlan/devcode/autonomedia-snapshot/`.
2. Verify file placement into allowed layers: `/storage/data/`, `/src/`, `/tests/`, `/src/web/templates/`.
3. Move strays to correct layers; keep backup at `/tmp/autonomedia-snapshot-backup/`.
4. Deliverable: project present & safe; OG files/copies retained.
5. Success: files in correct layers; project "there and safe".

### Phase 3 — Enforce 3-Layer Pattern (M20)
1. Purge legacy artifacts (`tests/M18/`, `tests/M16/`, etc.) via `python scripts/checks/verify_legacy_cleanup.py`.
2. Confirm `storage/data/mention_registry.json` exists.
3. Confirm HTML templates at `src/web/templates/`.
4. Deliverable: M20 compliance criteria satisfied → **100% directory compliance score**.
5. Success: no stray files outside allowed layers.

### Phase 4 — Integration & Test Verification (M20)
1. `uv run pytest tests/ -v`.
2. Run integration binding validation (Core→AI, Platform Adapters, Web, Data registries; browser-profile isolation).
3. Deliverable: M20 success criteria #2 & #3 — all unit tests pass; bindings valid.
4. Success: pytest exit 0; integration matrix valid.

### Phase 5 — Dashboard & Resume Development (M20 continuation)
1. `uv run uvicorn src.autonomedia.web.app:app --reload --port 8000`.
2. Verify routes: `GET /, /content, /platforms, /review, /analytics` → HTTP 200.
3. Deliverable: dev server running; dashboard accessible; development can continue.
4. Success: server running; green-light to resume dev.

## 4. Preparations / Required Checks Before Execution

- [ ] Create `plans/` dir at `/Users/bparlan/devcode/autonomedia-snapshot/plans/`
- [ ] Confirm `storage/data/` present — **confirmed present**
- [ ] Confirm audit scripts present — **confirmed present**
- [ ] Decide git restore strategy vs intentional M20 cleanup (must disambiguate deletions)
- [ ] Confirm backup `/tmp/autonomedia-snapshot-backup/` exists

## 5. Clarifications

1. Should Phase 2 run `git restore` now, or should Phase 1 audit decide whether the 93 deletions are intentional (M20 cleanup) or accidental?
2. Are milestones M17–M20 the current active recovery scope, or should we resume feature development after Phases 1–4 pass?
3. For Phase 5, is the deliverable the FastAPI/uvicorn dashboard on port 8000, or a specific in-app dashboard UI?
4. Agentic cadence: phase-by-phase with checkpoints, or run Phases 1→5 sequentially in one agentic pass?

## 6. Finalization Status

- Plan source: `/Users/bparlan/devcode/autonomedia-snapshot/plans/`
- Status at time of writing: finalized content drafted; final write → validation → report pending in this session.

## 7. Risks / Notes

- `/tmp/autonomedia-snapshot-backup/` is ephemeral; it is the safety net.
- M20 "100% compliance" is strict; some pre-existing files may intentionally live outside the 4 allowed layers; audit will surface them.
- The 93 git changes mix intentional cleanup vs accidental loss; Phase 1 audit must disambiguate before destructive cleanup.

