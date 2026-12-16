# AUTONOMEDIA — MILESTONES.md

Tracks project milestones, their states, and the canonical paths holding each record.
Procedures: `docs/WORKFLOW.md`. Current contract: `docs/SPEC.md`.

## Lifecycle

```
brainstorm → milestone → spec → verification → approve → implement → test
           → evaluate → close → archive
```

| Step | Artifact |
|---|---|
| Milestone | `docs/milestones/M{X}.md` |
| Spec | `docs/specs/M{X}S{Y}.md` |
| Verification | `docs/verifications/V-{spec}-NN.md` |
| Implementation | code + tests + `.omp/work_ledger.json` entry |
| Closure | `docs/archive/<M>-closure.md` |
| Pointers | `docs/state.json`, `docs/ROADMAP.md`, `docs/CHANGELOG.md` |

## Current state

- Active milestone: **None** — M25 closed 2026-12-14.
- Open specs or verifications: none. M25 is archived at
  `docs/archive/M25-closure.md`; its gate record remains
  `docs/verifications/V-M25-01.md`.
- Next contract: operator selection of the next milestone from the
  `docs/ROADMAP.md` backlog. Ledger `INC-22`..`INC-24` are `VERIFIED`; there is
  no increment in progress.

## History

| Milestone | Scope | State | Version |
|---|---|---|---|
| M0–M3 | Idea scheduling, multi-platform auth, AI rewriting, analytics | Superseded by INC-18 (publishing and provider calls retired) | `0.1.0`–`0.8.x` |
| M15 | Multi-platform expansion and authentication | Superseded by the session plane (INC-19) | `0.8.0` |
| M17 | Registry cleanup, single entry points, dead-code removal | Complete | `0.9.0` |
| MVP (INC-01..INC-17) | Shipped MVP surface | Complete | `0.9.0` |
| M18 / M18S1 (INC-18) | Publish path removed; drafts become the contents plane | Complete | `0.10.0` |
| M18 / M18S2 (INC-19) | Session plane, contents matrix, rail UI; INV-1..INV-5 | **Closed** 2026-12-12 | `0.11.0` |
| M19 (INC-20) | Bounded operator-triggered Mastodon publish; `approved_at`; publish attempts; compose status correction | **Closed** 2026-12-12 | `0.12.0` |
| M20 | CSV backlog import; generated per-platform drafts; per-content approval, pause and resume | **Closed** 2026-12-13 | `0.14.0` |
| M21–M23 | Paced content scheduler; six-platform publish verification; operator schedule rail and halt | **Closed** 2026-12-13 | `0.15.0` |
| M24 | Brand ledger; per-platform handle rendering; re-render; variants | **Closed** 2026-12-14 | `0.16.0` |
| M25 | Per-idea repeat policy and lifetime window; schema self-heal | **Closed** 2026-12-14 | `0.17.0` |

Historical detail: `_archive/2026-12-16_P0.5/plans/autonomedia-mvp-plan-v2.md` (INC-01..INC-17 commit table and
plan-vs-reality deltas). Retired milestone and system-map documents are in
`_archive/legacy/` — reference only, never imported and never edited.
