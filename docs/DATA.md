# AUTONOMEDIA — DATA.md

# DATABASE PHILOSOPHY

SQLite is the canonical data layer: one local file, no server, no network on a
read path. The schema below is the generated truth — `src/autonomedia/core/database.py`
(`INIT_SCHEMA`) is the only place tables are declared, and `init_db()` is
idempotent, so an old database gains new tables and columns on the next start.

The database supports scheduling, per-platform drafts, connection state and
compose attempts. There is no analytics table: analytics is not implemented.

---

# LOCAL SETUP

No server to start. The path comes from settings (`AUTONOMEDIA_DB_PATH`), and
tests point it at a throwaway file.

```bash
uv run autonomedia-ideas init-db
```

Inspection:
```bash
uv run python -c "import sqlite3,sys;c=sqlite3.connect(sys.argv[1]);print([r[0] for r in c.execute(\"select name from sqlite_master where type='table'\")])" runtime/autonomedia.db
```

---

# TABLES

## ideas

One row per idea. `platforms` and `verification_status` are JSON encoded as
text; `verification_status` is `{"<platform>": {"verified": true, "at": "..."}}`.

```sql
CREATE TABLE IF NOT EXISTS ideas (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'idea',
    status TEXT NOT NULL DEFAULT 'pending_rewrite',
    base_content TEXT,
    source_idea TEXT,
    link_url TEXT,
    batch_id TEXT,
    hashtags TEXT DEFAULT '[]',
    mentions TEXT DEFAULT '{}',
    ai_rewrites TEXT DEFAULT '[]',
    prepared_content TEXT DEFAULT '{}',
    platforms TEXT DEFAULT '[]',
    scheduled_at TIMESTAMP,
    attempt_count INTEGER DEFAULT 0,
    last_attempt_at TIMESTAMP,
    execution_duration REAL,
    error_log TEXT,
    metadata TEXT DEFAULT '{}',
    verification_status TEXT DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    cooldown_hours REAL DEFAULT 168
);
```

Status values are the canonical constants in `src/autonomedia/core/status.py`
(`pending_rewrite` → `rewriting` → `prepared` → `ready_to_post` → `posted` /
`published` / `failed`). `verifications` are a JSON column here, not a table.

---

## connections

Session-plane state, one row per platform. `status` is a cache of the last value
derived from the profile; `GET /api/connections` recomputes it from
`<profile>/session.json` before returning, so the file remains the truth.

```sql
CREATE TABLE IF NOT EXISTS connections (
    platform TEXT PRIMARY KEY,
    profile_path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'uninitialized',
    last_check TEXT
);
```

`verified_at` is not a column: the verification timestamp lives in
`session.json` (`FIELDS = handle, verified_at, viewport, user_agent`).
`GET /api/connections` returns exactly the four columns above, with `status`
recomputed from `session.json`; the handle and timestamps are read from that
file only.

---

## contents

One draft per (idea, platform, spec). An operator edit appends a new row with an
incremented `spec_id`; earlier rows are never mutated, so every draft stays
traceable. `provider='template'`, `model='v1'` for the deterministic renderer.

```sql
CREATE TABLE IF NOT EXISTS contents (
    id TEXT PRIMARY KEY,
    idea_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    spec_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(idea_id, platform, spec_id)
);
```

---

## post_history

Append-only attempt log: one row per platform and attempt, with no uniqueness
constraint. `content_id` links an attempt to the draft that was typed into the
composer. The compose path writes `status='success'`; a compose failure writes
`status='failed'` with `error_log`.

```sql
CREATE TABLE IF NOT EXISTS post_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    status TEXT NOT NULL,
    error_log TEXT,
    published_url TEXT,
    execution_duration REAL,
    last_posted_at TIMESTAMP,
    content_id TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## posting_logs

Per-platform compose log used by the browser layer (status, optional screenshot
path, error). Nothing reads it on a request path yet.

```sql
CREATE TABLE IF NOT EXISTS posting_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id TEXT,
    platform TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    screenshot_path TEXT,
    error_log TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## session.json (on disk, not a table)

`runtime/browser_profiles/<platform>/session.json` holds
`{platform, handle, verified_at, fingerprint, last_check}` and no secret:
cookies live in the browser profile, never in this file. `connection_status()`
derives `green` (< 24 h with a handle), `expired`, `uninitialized` or `unknown`
from it, with no browser launch.

---

# RETIRED TABLES

`platform_health` (health/token model), `browser_sessions`, the Postgres
`content` table and the `platforms.is_paused` flag are gone. Connection state now
lives in `connections` + `session.json`; pause/resume is not implemented.

---

# CONTENT INGESTION STRATEGY

Initial source:
* `POST /api/ideas` from the dashboard's Ideas view (topic, base content, platforms)
* `just create-idea "Topic" "Base content" "mastodon"` for scripted capture

Refinement source:
* `PUT /api/contents/{idea_id}/{platform}` appends an operator-edited draft row;
  the earlier row is never mutated.
* `latest_content(idea_id, platform)` is what the scheduler types, so editing a
  draft is the way to change what gets composed.

Future source:
* External capture endpoints (browser extensions) writing the `ideas` table
* Ingestion pipelines from notes or RSS

---

# TRACKING STRATEGY

Every platform should receive:
* unique UTM parameters
* per-platform analytics attribution

Example:
```text
?utm_source=x
?utm_source=linkedin
```

---

# ANALYTICS PHILOSOPHY

Analytics is an operational feedback engine, not vanity charts.

Track Operational Metrics:
* publish success/failure rates
* session health status
* token cost efficiency
* worker uptime

Track Content Performance:
* which AI rewrites were approved
* platform underperformance
* scheduling quality

Future analytics may include:
* impressions
* engagement (likes, shares) post-publish

---

# STORAGE POLICY

All screenshots stored locally.

Recommended structure:
```text
storage/screenshots/
```

All logs stored locally.

Recommended structure:
```text
storage/logs/
```

---

# FAILURE OBSERVABILITY

Every failure must include:
* structured log
* screenshot
* platform metadata
* error details

No silent failures allowed.