# Design → Code Drift Report — 2026-12-12

Scope: `docs/SPEC.md`, `README.md`, `docs/PLATFORM_ABSTRACTION.md`, `docs/FRAMEWORK.md`,
`docs/PLAYBOOK.md` compared against `src/` and `frontend/`. Baseline: `v0.13.0`, INC-20.

Method: heading/claim extraction, then symbol search (`grep`, file reads). No source files
were modified at report time; the resulting patch is recorded in §6.

---

## 1. Missing Features (designed, not implemented)

| Claim | Source | Reality |
|---|---|---|
| `post(content, options)` as the handler contract | `docs/PLATFORM_ABSTRACTION.md:14, :62, :195` | No `post` anywhere. The abstract method is `compose()` — `src/autonomedia/core/platform/base.py:115-118`. Publishing lives outside the handler layer (`autonomedia.publish`, M19). |
| `batch_post(contents, options)` | `docs/PLATFORM_ABSTRACTION.md:78` | Absent; no batch surface exists. |
| Threads, Bluesky, Facebook Pages handlers | `docs/PLATFORM_ABSTRACTION.md`, `docs/FRAMEWORK.md` platform tree | The packages exist but are empty: `src/autonomedia/platforms/{threads,bluesky,facebook_pages}/__init__.py` are 0 bytes. `get_supported_platforms()` (`core/platform/__init__.py:336-343`) returns only `linkedin, mastodon, x`. The directory names imply support that does not exist. |

## 2. Incomplete Models (partial implementations vs. design)

- **Handler contract is not uniform.** LinkedIn and Mastodon implement `format_post()` +
  `compose()` (`platforms/linkedin/task_handler.py:128,213`; `platforms/mastodon/task_handler.py:117,212`).
  X implements only `compose()` (`platforms/x/task_handler.py:152`) and formats through
  `format_tweet()`; `content/render.py:40` therefore has to instantiate a throwaway
  `XHandler(profile_dir)` just to format text. Nothing in `PlatformHandler` declares
  `format_post`, so the three handlers are only interchangeable by convention.
- **`status.py` docstring describes a lifecycle the runtime never executes.**
  `core/status.py:4-6` claims `pending_rewrite → needs_review → ready_to_post → publishing →
  published`, while the compose path writes only `pending_rewrite` / `ready_to_post`
  (README §Lifecycle, `docs/SPEC.md`). `needs_review`, `publishing`, `published`, `missed` are
  vocabulary without a writer on any path exercised by the shipped rail.
- **Retry model is declared but unused.** `PlatformHandler.with_retry`
  (`core/platform/base.py:83-113`) exists; no handler calls it (grep: only the definition and a
  compiled `.pyc`). `docs/PLATFORM_ABSTRACTION.md:20` ("retry logic with exponential backoff,
  max 3 attempts") describes a code path that never runs.

## 3. Logic Shortcuts (code/docs that no longer say the same thing)

- **`scheduler.py:1-8` still claims a deterministic render.** The docstring says each pass
  "renders a deterministic per-platform draft into `contents`". Since INC-20 the first draft is
  written by the FreeLLMAPI gateway and only then stored (`content/drafts.py`, `ai/freellmapi/`).
  The stored-row reuse part is accurate; the "deterministic" part is stale.
- **`docs/PLAYBOOK.md:204`** still lists "deterministic orchestration of AI rewrite module for
  `Idea` content" under AI Overreach — it contradicts INV-3 as amended in M20.
- **Randomized viewport / anti-detection claim.** `docs/PLATFORM_ABSTRACTION.md:23` says handlers
  randomize viewport sizes. The browser plane uses one fixed, host-derived fingerprint
  (`browser/session.py: fingerprint()`, viewport 1440×900, logged at launch as a constant).
  Randomization is limited to typing jitter and inter-action delays.

## 4. Architectural Divergence

- **`docs/PLATFORM_ABSTRACTION.md` describes the pre-M18 layering** (handler owns posting,
  retries, anti-detection, viewport). The shipped layering splits responsibility:
  `browser/` owns profile, fingerprint, session TTL and human-speed typing; `platforms/*`
  own selectors and compose-only interaction; `publish/` owns the single operator-triggered
  submit. The document is not just out of date in details — its responsibility map is inverted
  relative to the code.
- **Served UI is read from disk while routes bind at process start.** `web/app.py:read_root`
  re-reads `frontend/public/index.html` on every request and StaticFiles serves `frontend/static`
  live, but routers are frozen when the ASGI app is created. A long-running process therefore
  pairs current HTML/JS with an old API surface. This is the structural condition behind the
  reported left-panel failure (see §5); it is an architectural divergence from the "rail is part
  of the app" model in `docs/FRAMEWORK.md`.

---

## 5. Observed defect that is *not* source drift: the 404 on the left panel

Live evidence from the machine, not from the tree:

- `127.0.0.1:8137` is a **process started 2026-12-11 22:25** with
  `AUTONOMEDIA_DB_PATH=/tmp/inc13_ui.db`.
- Its route table: `/`, `/api/health`, `/api/ideas`, `/api/ideas/{idea_id}/approve`,
  `/api/post/{idea_id}`. **No `/api/connections`, no `/api/contents`, no `/api/preview`**.
- Its `/api/health` still returns the old shape `{"database","runtime","tests","src"}` with no
  `version`/`increment`.
- It serves the *current* `index.html` from disk, so the new rail script runs against the old API:
  `GET /api/connections` → 404 → "connections: unknown"; `data.version` → `undefined` →
  "version undefined · undefined".

Against the current tree the panel is correct. `uvicorn autonomedia.web.app:app --port 8123`
(health `0.13.0` / INC-20) renders:

```
version 0.13.0 · INC-20
1 of 3 platforms connected
SYSTEM   db: ok · runtime: ok · tests: ok · src: ok
CONNECTED linkedin: uninitialized · mastodon: green · x: uninitialized
```

Screenshot: `storage/screenshots/rail-left-panel-current.png`.

**Remediation is operational, not a patch:** stop the 8137 process and serve the current code
(`just serve` → port 8000). The only code-level hardening worth considering is failing the rail
loudly on a health payload without `version`, or refusing to serve HTML whose build stamp is
newer than the process.

---

### Summary

| Class | Count | Severity |
|---|---|---|
| Missing features | 3 | low (two are dead docs; one is empty packages masquerading as platforms) |
| Incomplete models | 3 | low–medium (non-uniform handler contract affects `render.py`) |
| Logic shortcuts | 3 | low (comments/docs only) |
| Architectural divergence | 2 | medium (`PLATFORM_ABSTRACTION.md` responsibility map; live-UI / frozen-API skew) |
| Operational (not drift) | 1 | the reported 404 + missing version |

---

## 6. Resolution (patch applied after this report)

| § | Item | Resolution | Verified by |
|---|---|---|---|
| 1 | `post()` / `batch_post()` / platform tree in `PLATFORM_ABSTRACTION.md` | Document rewritten: compose-only contract, no batch surface, reserved packages named as such. `docs/FRAMEWORK.md:37` adapter description and `:359` tree corrected. | `grep -rn "batch_post\|post(content" docs/*.md` → none |
| 1 | Threads / Bluesky / Facebook Pages implied support | Kept as reserved packages; now explicitly documented as reserved and unregistered in `PLATFORM_ABSTRACTION.md` and `FRAMEWORK.md`. | `get_supported_platforms()` still returns `linkedin, mastodon, x` |
| 2 | Non-uniform handler contract | `format_post(content, tags, link)` is now abstract on `PlatformHandler`; X implements it (`format_tweet` replaced), LinkedIn splits its title inside the handler, Mastodon parameters renamed. `render.py` dispatches through one table, no per-platform branches. | `PlatformHandler.__abstractmethods__` → `{compose, format_post, get_rate_limit_status}`; rendered output byte-identical to `HEAD` for 4 inputs × 3 platforms |
| 2 | `status.py` lifecycle docstring | Rewritten to the two statuses the runtime writes, with the rest marked reserved. | `uv run mypy` (status.py is in the typed set) |
| 2 | Declared-but-unused retry model | `PlatformHandler.with_retry` and its five retry attributes deleted; the doc no longer claims retries. | `grep -rn with_retry src tests` → none |
| 3 | "deterministic render" in `scheduler.py` docstring | Now states one model rewrite per idea/platform on first use, then the stored row. | `uv run mypy` (scheduler.py is in the typed set) |
| 3 | `PLAYBOOK.md` AI Overreach contradicts INV-3 | Section rewritten around INV-3: one rewrite per idea/platform, stored, no regeneration; failures retry on the next pass. | read-back |
| 3 | Viewport randomization claim | Replaced with what the code does: one fixed host-derived fingerprint (Chromium UA, 1440×900), typing jitter and delays only. | `docs/PLATFORM_ABSTRACTION.md` §anti-detection |
| 4 | `PLATFORM_ABSTRACTION.md` responsibility map | Rewritten with the shipped layer/ownership table (`browser` / `platforms` / `core.platform` / `content.render` / `publish`). | read-back |
| 4 | Disk-served UI vs. frozen routes | Not patched: by design (`read_root` re-reads HTML, routers bind once). Recorded as a non-goal; restart-on-deploy stays the remedy. | — |
| 5 | 404 left panel, `version undefined` | Leftover `8137` process (started 2026-12-11, `/tmp/inc13_ui.db`, pre-M18 routes) stopped. The current app serves `version 0.13.0 · INC-20` with a live connections panel. | screenshot `storage/screenshots/rail-left-panel-current.png` |

Checks run after the patch: `uv run ruff check src/ tests/` (pass), `uv run ruff format
--check` on the touched files (pass), `uv run mypy` (15 files, no issues), `uv run python -m
pytest tests/unit -q` (308 passed), and a render comparison against `HEAD` (identical output).
