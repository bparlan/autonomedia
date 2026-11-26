# Consolidation Guide — Replace `autonomedia/` with snapshot content

**Model:** `autonomedia-snapshot/` content is **authoritative** (the good, complete tree). `~/devcode/autonomedia/` is just the better folder name/location. This guide **swaps** snapshot content into `autonomedia/`, replacing canonical's stale working tree, while preserving git history (both repos share commit `b4f01db`).

**Goal:** Single unified project root at `~/devcode/autonomedia/` containing snapshot's content. Everything else (historical `autonomedia-snapshot/`) stays intact as `autonomedia/snapshot/` read-only reference.

**Working repo:** `~/devcode/autonomedia/` (branch `main`, commit `b4f01db`)
**Source repo:** `~/devcode/autonomedia-snapshot/` (branch `bparlan/autonomedia`, same commit `b4f01db`)

---

## Current folder state (verified)

| Tree | Path | Commits | Uncommitted | Untracked | Status |
|------|------|---------|-------------|-----------|--------|
| Canonical | `~/devcode/autonomedia/` | 62 | 272 (223 deleted + 49 modified) | 18 | Stale working tree |
| Snapshot | `~/devcode/autonomedia-snapshot/` | 62 | 115 (92 deleted + 7 modified) | 16 | Authoritative content |

Both share identical history → safe to wipe canonical's working tree and replace with snapshot's.

**Snapshot's notable contents:**
- `src/database/` — working DB layer (`client.py`, `schema.py`, `__init__.py`) + `src/autonomedia/database/` re-export shim
- `src/web/` — `app.py` web entry (canonical lacks `src/web/`)
- `tests/M20/` — 23 test files (incl. `tests/M20/S2/` subdir; duplicate basename `test_integration_bindings.py` exists in root M20 and S2 — keep under `snapshot/` only to avoid pytest collection collision)
- `milestones/M20/` — full M20 milestone set + `milestones/archive/` (M1–M18)
- `plans/` — `CONSOLIDATION.md`, `2026-11-26_DRIFT_REPORT.md`, `concepts_brief.md`
- `src/autonomedia/core/database.py` — **has verified `SyntaxError` at line 17** (unterminated string). Kept verbatim per snapshot-authority model; fix during AEF/M20 continuation, not here.
- `pyproject.toml` / `uv.lock` — identical to canonical (no conflict)

---

## Phase 0 — Pre-flight + back up canonical-only files

Canonical's working tree has files snapshot does NOT have. Back those up before wiping (they'll be lost).

```bash
cd ~/devcode/autonomedia

# 1. Confirm shared base commit
git rev-parse HEAD              # expect b4f01db
cd ../autonomedia-snapshot
git rev-parse HEAD              # expect b4f01db

# 2. List canonical-only untracked files to back up (excluded by rsync into snapshot)
cd ~/devcode/autonomedia
git status --short | grep '^??'
```

Canonical-only untracked files (to preserve manually before swap):
- `.config/`, `RUNNING.md`, `_archive/README.md`, `_archive/src_legacy/`
- `docs/archive/`, `docs/diagrams/`, `docs/plans/`, `docs/verifications/`
- `plans/`, `reports/`, `salvage/`, `tests/archive/`
- `src/autonomedia/api/models.py`, `src/autonomedia/web/app.py`, `src/autonomedia/web/templates/`
- `tests/integration/platforms/`, plus root `simple_test.py`, `test_*.py`, `verify_implementation.py`, `conftest.py`

Back up whatever you want to keep:

```bash
cd ~/devcode/autonomedia
mkdir -p /tmp/autonomedia-canonical-backup
cp -a .config RUNNING.md _archive docs/archive docs/plans docs/verifications plans reports salvage tests/archive /tmp/autonomedia-canonical-backup/ 2>/dev/null || true
cp -a src/autonomedia/api/models.py src/autonomedia/web /tmp/autonomedia-canonical-backup/src-autonomedia/ 2>/dev/null || true
cp -a tests/integration/platforms simple_test.py test_*.py verify_implementation.py conftest.py /tmp/autonomedia-canonical-backup/ 2>/dev/null || true
```

> `storage/data/*.json` integration reports are generated artifacts — not backed up (regenerable).

---

## Phase 1 — Swap snapshot content into `autonomedia/`

Replace canonical's working tree with snapshot's, preserving `.git` history.

```bash
cd ~/devcode/autonomedia

# Safety: stash nothing (working tree will be replaced wholesale; backups above are your safety net)

# Remove canonical working-tree content (keep .git, .venv, caches)
find . -mindepth 1 -maxdepth 1 ! -name '.git' ! -name '.venv' ! -name '__pycache__' ! -name '.pytest_cache' ! -name '.ruff_cache' -exec rm -rf {} + 2>/dev/null || true

# Copy snapshot content in (excludes git internals, venv, caches)
rsync -a \
  --exclude='.git' \
  --exclude='.venv' \
  --exclude='__pycache__' \
  --exclude='.pytest_cache' \
  --exclude='.ruff_cache' \
  --exclude='*.egg-info' \
  --exclude='.DS_Store' \
  ../autonomedia-snapshot/ .

# Verify
git status --short | head -20
ls src/ src/web src/database 2>/dev/null
```

Result: `autonomedia/` now holds snapshot's content under its own `.git` history. Original `autonomedia-snapshot/` is untouched on disk.

---

## Phase 2 — Preserve snapshot intact as `autonomedia/snapshot/`

Copy the entire snapshot tree into `autonomedia/snapshot/` as a read-only historical reference.

```bash
cd ~/devcode/autonomedia

mkdir -p snapshot
rsync -a \
  --exclude='.git' \
  --exclude='.venv' \
  --exclude='__pycache__' \
  --exclude='.pytest_cache' \
  --exclude='.ruff_cache' \
  --exclude='*.egg-info' \
  --exclude='.DS_Store' \
  ../autonomedia-snapshot/ snapshot/

# Verify
ls snapshot/ | head
find snapshot/tests/M20 -name '*.py' | wc -l   # expect 23
```

`snapshot/` is NOT edited after this — it's the archival record. Its source files get committed (tracked); its caches are ignored via `.gitignore`.

---

## Phase 3 — `.gitignore`

Write a single merged, deduplicated `.gitignore` to `autonomedia/.gitignore`. Union of both trees' ignores, plus consolidation-specific entries. Verified not to ignore currently-tracked files.

```gitignore
# =============================================================================
# Python
# =============================================================================
__pycache__/
*.py[cod]
*.so
.python-version

# =============================================================================
# Tooling / caches
# =============================================================================
.mypy_cache/
.pytest_cache/
.ruff_cache/
.coverage
.omp/
.pi/

# =============================================================================
# Virtual env
# =============================================================================
.venv/

# =============================================================================
# Runtime / generated state (never commit)
# =============================================================================
runtime/
artifacts/
storage/data/
storage/logs/
storage/screenshots/
graphify-out/
reports/*.html
session-analysis.md

# =============================================================================
# Browser automation / Playwright
# =============================================================================
playwright/.auth/
browser_data/
*.sqlite
*.db
*.ldb
LOCK
LOG
LOG.old
**/profiles/
**/sessions/
**/user-data-dir/
*.session
*.lock
*.log

# =============================================================================
# IDE
# =============================================================================
.vscode/
.idea/

# =============================================================================
# Secrets
# =============================================================================
.env
.env.*

# =============================================================================
# OS / noise
# =============================================================================
.DS_Store
*.bak
*.dmg

# =============================================================================
# Build / dist artifacts
# =============================================================================
src/autonomedia.egg-info/
*.egg-info/
dist/
build/

# =============================================================================
# Snapshot archive (preserved reference; source tracked, caches ignored)
# =============================================================================
snapshot/.git/
snapshot/.venv/
snapshot/__pycache__/
snapshot/.pytest_cache/
snapshot/.ruff_cache/
snapshot/*.egg-info/
snapshot/.DS_Store

# =============================================================================
# Transfer bundles (one-off)
# =============================================================================
autonomedia-snapshot.zip
```

Apply it:

```bash
cd ~/devcode/autonomedia
cp ../autonomedia-snapshot/.gitignore .gitignore   # then merge in the block above manually
```

Verify nothing tracked gets ignored:

```bash
git check-ignore --no-index -n src/database/client.py src/web/app.py && echo "PROBLEM: tracked file ignored" || echo "OK: tracked files not ignored"
```

---

## Phase 4 — Post-swap verification

`autonomedia/` content now matches snapshot. Run the cheapest checks that matter:

1. **Compile snapshot's package** (will surface `database.py` SyntaxError — expected, fix during AEF continuation):
```bash
cd ~/devcode/autonomedia
python3 -m py_compile src/autonomedia/core/database.py   # expect SyntaxError (known, deferred)
python3 -m py_compile src/database/client.py src/database/schema.py
```

2. **Pytest collection baseline** (snapshot tests may collide on `test_integration_bindings.py` basename between `tests/M20/` and `tests/M20/S2/` — run from `tests/M20/` only if needed):
```bash
uv run pytest tests/M20/ --collect-only -q   # note collection may error on duplicate basename; keep M20 tests under snapshot/ only if it blocks
```

3. **Confirm tree matches snapshot**:
```bash
diff -rq --exclude='.git' --exclude='__pycache__' --exclude='.venv' --exclude='*.egg-info' ../autonomedia-snapshot/ . | grep -v '^Only in' | head
```

---

## Phase 5 — Git + GitHub

```bash
cd ~/devcode/autonomedia

# Stage everything (content swap + snapshot archive + gitignore)
git add -A

# Review before committing
git status --short | head -40
git diff --cached --stat | tail -5

# Commit
git commit -m "chore: replace autonomedia working tree with snapshot content

- Bring authoritative snapshot content into autonomedia/ (same base commit b4f01db)
- Preserve full snapshot as snapshot/ read-only historical reference
- Merged deduplicated .gitignore
- Snapshot's core/database.py has known SyntaxError (line 17) - deferred to AEF/M20 continuation"

# Remote already exists (verified); set-url is idempotent
git remote set-url origin https://github.com/bparlan/autonomedia.git

# Push
git push -u origin main
```

If `main` on GitHub has different history you intend to overwrite:

```bash
git push -u origin main --force-with-lease   # only if you own the repo
```

---

## Rollback

If anything goes wrong, `~/devcode/autonomedia-snapshot/` is untouched on disk. To undo in `autonomedia/`:

```bash
cd ~/devcode/autonomedia
git reset --hard HEAD~1   # undoes the consolidation commit
```

Then re-run the phases.

---

## M20 continuation (next, after consolidation)

**M20 is set aside during consolidation.** After the swap is complete and committed:

1. Fix `src/autonomedia/core/database.py` SyntaxError (line 17, unterminated string literal).
2. Resolve `tests/M20/test_integration_bindings.py` duplicate basename (root M20 vs `S2/` subdir) so pytest collects cleanly.
3. Run full suite: `uv run pytest tests/ -q`.
4. Continue M20 milestone implementations (AEF) from the now-unified `autonomedia/` root.
