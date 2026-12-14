# AUTONOMEDIA — WORKFLOW.md

How work moves from an idea to a shipped, recorded increment. This file is the operational
cadence; `docs/MILESTONES.md` holds lifecycle states, `docs/PLAYBOOK.md` holds runtime
procedures.

## Unit of work

One *increment* (`INC-nn`) inside a milestone. An increment owns:

- a file allowlist (`.omp/work_ledger.json` → `increments[].allowlist`),
- its tests,
- one implementation commit, followed by one state-plane commit.

## The loop

| Stage | Produces |
|---|---|
| 1. Input | `concepts_brief.md` (brainstorm output) or an issue |
| 2. Milestone | `docs/milestones/M{X}.md` — goals, locked decisions, invariants, acceptance |
| 3a. Spec | `docs/specs/M{X}S{Y}.md` — the implementation contract |
| 3b. Verification | `docs/verifications/V-{spec}-NN.md` — exact commands and expected output |
| 4. Approve | operator sign-off, recorded in the milestone header |
| 5. Implement | code + tests; ledger entry `status: pending` |
| 6. Test | tests under `tests/`; written before or with the code, never after "it works" |
| 7. Evaluate | `just verify` (check + collect + unit + integration + E2E); `just gate <scope>` for scope compliance |
| 8. Close | ledger `status: VERIFIED` + `shipped_in`; CHANGELOG + ROADMAP; closure record |
| 9. Archive | superseded artifacts to `_archive/` |

A milestone's terminal artifact is `docs/archive/<M>-closure.md`: increments, invariant
evidence, acceptance result, caveats carried forward, artifacts retired.

## Gates

```bash
just check                                  # ruff check src/ scripts/checks tests/ + mypy
just test-collect tests/                    # collection validity, no execution
just gate <scope> [paths]                   # check + collect + scope gate
just verify                                 # check + collect + unit + integration + E2E
uv run python -m pytest -q                  # behaviour
```

- **Scope gate** (`scripts/checks/scope_gate.py`, standard library only): every changed path —
  staged, unstaged, untracked, and both sides of a rename — must fall inside the
  comma-separated allowlist. `.omp/graph/` and `.omp/worktrees/` are ignored. Exit 1 on drift.
- **CI parity**: the workflow provisions `just`, uv, and Chromium on ubuntu-24.04 and then runs
  `just verify`; no gate command is restated in YAML, so local and hosted checks cannot drift.
  The graph scope gate stays local (no `.lbug` artifact on hosted runners).
- **Static validity**: after editing a `.py` file, `uv run python -m py_compile <file>`; after
  changing an import path, import the module (compilation does not catch `ModuleNotFoundError`).
- One writer per worktree. State-plane files (`docs/state.json`, `.omp/work_ledger.json`) are
  committed by the operator that wrote them.
- HITL: `run_state` is a reporting record, not an enforcement mechanism. Nothing in the code
  path serialises operators; the lease/`ACTIVE` abstraction was never exercised.

## Recording

- `.omp/work_ledger.json` — increments with `status` (`pending` / `in_progress` / `VERIFIED`),
  `allowlist`, `shipped_allowlist`, `shipped_in`.
- `docs/state.json` — live pointers: `active_milestone`, `pipeline_stage`, `status`,
  `maintenance_tip`, `last_audit_verdict`.
- `docs/milestones/M{X}.md` — status header plus a pointer to its closure record.
- `docs/CHANGELOG.md` — user-visible version changes only.
- `docs/ROADMAP.md` — phase status, one line per milestone.

## Archival policy

`_archive/` is frozen history: never edited, never imported, excluded from lint and from the
scope gate. Moving something there is a rename; deleting it is not the default. Two live
structures for one concern are not allowed.

## Versioning

`src/autonomedia/__init__.py:__version__` is the only version source. Bump it together with
`pyproject.toml` and `CHANGELOG.md`; `GET /api/health` reports it.
