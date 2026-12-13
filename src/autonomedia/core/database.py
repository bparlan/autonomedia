"""Async/Sync database operations for the minimal posting system using SQLite.

This module owns the schema (single source of truth) and the posting state
model: platform readiness is derived from ``post_history``, an idea reaches
the terminal ``posted`` status only after every verified platform succeeded,
and cooldown is measured from the latest success, not from row creation.
"""

import json
import sqlite3
import threading
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from autonomedia.browser.session import connection_status
from autonomedia.core.config import PLATFORMS, settings
from autonomedia.core.status import (
    ATTEMPTING,
    COMPOSED,
    FAILED,
    NEEDS_REVIEW,
    PENDING_REWRITE,
    POSTED,
    PUBLISHED,
    PUBLISHING,
    READY_TO_POST,
    UNINITIALIZED,
)

__all__ = [
    "INIT_SCHEMA",
    "close_connection",
    "approve_content",
    "approve_idea",
    "async_approve_content",
    "async_approve_idea",
    "async_get_content",
    "async_get_contents",
    "async_get_idea",
    "async_get_ideas_by_status",
    "async_get_post_history",
    "async_get_ready_ideas",
    "async_init_db",
    "async_list_connections",
    "async_claim_idea_for_publish",
    "async_finish_publish_attempt",
    "async_list_contents",
    "async_mark_posted",
    "async_pause_content",
    "async_resume_content",
    "async_upsert_imported_idea",
    "async_has_compose_attempt",
    "async_latest_compose_attempt",
    "async_record_compose",
    "async_release_claim",
    "async_start_publish_attempt",
    "async_record_post",
    "async_save_content",
    "async_set_verification",
    "async_store_idea",
    "async_update_idea_status",
    "get_idea",
    "get_ideas_by_status",
    "pause_content",
    "resume_content",
    "upsert_imported_idea",
    "get_post_history",
    "has_compose_attempt",
    "latest_compose_attempt",
    "latest_posts_for_ideas",
    "record_compose",
    "claim_idea_for_publish",
    "finish_publish_attempt",
    "get_pool",
    "list_connections",
    "list_contents",
    "latest_content",
    "save_content",
    "upsert_connection",
    "get_ready_ideas",
    "init_db",
    "mark_posted",
    "record_post",
    "release_claim",
    "start_publish_attempt",
    "set_verification",
    "store_idea",
    "update_idea_status",
]

# Module-level RLock: guards every public function's execute+commit pair so
# concurrent worker threads cannot interleave on the shared SQLite connection.
_db_lock = threading.RLock()

COLUMNS_STR = (
    "id, topic, base_content, status, platforms, verification_status, "
    "created_at, cooldown_hours, type, source_idea, link_url, batch_id, "
    "hashtags, mentions, ai_rewrites, prepared_content, scheduled_at, "
    "error_log, metadata, attempt_count, last_attempt_at, approved_at"
)

# Retry policy shared by the scheduler loop and manual one-shot posting.
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 60


def _post_history_ddl(table: str = "post_history") -> str:
    """Post history is append-only: one row per platform and attempt."""
    return f"""
CREATE TABLE IF NOT EXISTS {table} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    status TEXT NOT NULL,
    error_log TEXT,
    published_url TEXT,
    execution_duration REAL,
    last_posted_at TIMESTAMP,
    content_id TEXT,
    observed_text TEXT,
    evidence_path TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);"""


POST_HISTORY_DDL = _post_history_ddl()

INIT_SCHEMA = """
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
    approved_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    cooldown_hours REAL DEFAULT 168
);

__POST_HISTORY_DDL__

CREATE TABLE IF NOT EXISTS connections (
    platform TEXT PRIMARY KEY,
    profile_path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'uninitialized',
    last_check TEXT
);

CREATE TABLE IF NOT EXISTS contents (
    id TEXT PRIMARY KEY,
    idea_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    spec_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    body TEXT NOT NULL,
    approved_at TIMESTAMP,
    paused_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(idea_id, platform, spec_id)
);

CREATE TABLE IF NOT EXISTS posting_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id TEXT,
    platform TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    screenshot_path TEXT,
    error_log TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""".replace("__POST_HISTORY_DDL__", POST_HISTORY_DDL)

# Module-level connection: tests point AUTONOMEDIA_DB_PATH at a throwaway file
# and call close_connection() between cases.
_conn: sqlite3.Connection | None = None


def _db_path() -> str:
    return str(settings.db_path)


def get_pool() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        path = _db_path()
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        if path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL")
        cursor = conn.cursor()
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='ideas';"
        )
        if not cursor.fetchone():
            cursor.executescript(INIT_SCHEMA)
        conn.commit()
        _conn = conn
    return _conn


def close_connection() -> None:
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def _verified_platforms(raw: str | None) -> set[str]:
    """Return verified platform names from a verification_status payload.

    Accepts both the canonical ``{platform: {"verified": bool}}`` shape and
    the legacy ``{platform: bool}`` shape.
    """
    data = json.loads(raw or "{}")

    def verified(value: Any) -> bool:
        if isinstance(value, dict):
            return bool(value.get("verified", False))
        return bool(value)

    return {platform for platform, value in data.items() if verified(value)}


def init_db() -> sqlite3.Connection:
    with _db_lock:
        conn = get_pool()
        conn.executescript(INIT_SCHEMA)
        _migrate_schema(conn)
        conn.commit()
        return conn


def store_idea(
    topic: str,
    base_content: str,
    platforms: list[str],
    cooldown_hours: float = 168.0,
) -> str:
    """Store a new idea and return its ID."""
    idea_id = str(uuid.uuid4())
    with _db_lock:
        conn = get_pool()
        conn.execute(
            f"""
            INSERT INTO ideas (
                id, topic, base_content, platforms, cooldown_hours, type, status
            )
            VALUES (?, ?, ?, ?, ?, 'idea', {PENDING_REWRITE!r})
            """,
            (idea_id, topic, base_content, json.dumps(platforms), cooldown_hours),
        )
        conn.commit()
    return idea_id


def upsert_imported_idea(
    idea_id: str,
    topic: str,
    base_content: str,
    platforms: list[str],
    *,
    idea_type: str,
    batch_id: str,
    link_url: str | None = None,
    hashtags: list[str] | None = None,
    mentions: list[str] | None = None,
    status: str = PENDING_REWRITE,
    cooldown_hours: float = 168.0,
) -> bool:
    """Insert one CSV row under its original id; return True when it is new.

    A repeated import is a no-op: the row keeps its status, approvals and
    drafts, so re-running the exporter never resets editorial state.
    """
    with _db_lock:
        conn = get_pool()
        cursor = conn.execute(
            """
            INSERT INTO ideas (
                id, topic, base_content, platforms, cooldown_hours, type,
                status, source_idea, link_url, batch_id, hashtags, mentions
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING
            """,
            (
                idea_id,
                topic,
                base_content,
                json.dumps(platforms),
                cooldown_hours,
                idea_type,
                status,
                "csv-import",
                link_url,
                batch_id,
                json.dumps(hashtags or []),
                json.dumps(mentions or []),
            ),
        )
        conn.commit()
        return cursor.rowcount > 0


def get_idea(idea_id: str) -> dict[str, Any] | None:
    """Retrieve idea by ID."""
    with _db_lock:
        conn = get_pool()
        cursor = conn.execute(
            f"""
            SELECT {COLUMNS_STR}
            FROM ideas
            WHERE id = ?
            """,
            (idea_id,),
        )
        row = cursor.fetchone()
        if not row:
            return None
        return dict(row)


def get_ideas_by_status(
    status: str | None = None,
    *,
    q: str | None = None,
    platform: str | None = None,
    batch_id: str | None = None,
    limit: int | None = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return ideas with optional filters and per-idea draft coverage.

    Rows are returned using ``COLUMNS_STR`` so the shape matches
    ``get_idea`` and ``get_ready_ideas``, plus ``draft_platforms``,
    ``draft_count`` and ``latest_draft_at``.
    """
    clauses: list[str] = []
    params: list[Any] = []
    if status is not None:
        clauses.append("i.status = ?")
        params.append(status)
    if q:
        needle = f"%{q}%"
        clauses.append(
            "(i.topic LIKE ? OR i.base_content LIKE ? OR i.id LIKE ?)"
        )
        params.extend([needle, needle, needle])
    if platform:
        clauses.append("instr(i.platforms, ?) > 0")
        params.append(f'"{platform}"')
    if batch_id:
        clauses.append("i.batch_id = ?")
        params.append(batch_id)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    safe_limit = max(0, min(limit, 500)) if limit is not None else None
    limit_sql = (
        f" LIMIT {safe_limit} OFFSET {max(0, offset)}"
        if safe_limit is not None
        else ""
    )
    sql = f"""
        SELECT i.*,
               (SELECT COUNT(DISTINCT c.platform) FROM contents c
                WHERE c.idea_id = i.id) AS draft_platforms,
               (SELECT COUNT(*) FROM contents c
                WHERE c.idea_id = i.id) AS draft_count,
               (SELECT MAX(c.created_at) FROM contents c
                WHERE c.idea_id = i.id) AS latest_draft_at
        FROM ideas i
        {where}
        ORDER BY i.created_at DESC, i.id DESC
        {limit_sql}
    """
    with _db_lock:
        rows = get_pool().execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def update_idea_status(
    idea_id: str, status: str, verification_status: dict[str, Any] | None = None
) -> None:
    """Update idea status and optionally verification_status."""
    with _db_lock:
        conn = get_pool()
        if verification_status is not None:
            conn.execute(
                """
                UPDATE ideas
                SET status = ?, verification_status = ?
                WHERE id = ?
                """,
                (status, json.dumps(verification_status), idea_id),
            )
        else:
            conn.execute(
                """
                UPDATE ideas
                SET status = ?
                WHERE id = ?
                """,
                (status, idea_id),
            )
        conn.commit()


def set_verification(idea_id: str, platform: str, verified: bool) -> None:
    """Set verification status for a platform."""
    with _db_lock:
        conn = get_pool()
        cursor = conn.execute(
            "SELECT verification_status FROM ideas WHERE id = ?", (idea_id,)
        )
        row = cursor.fetchone()
        if not row:
            return

        v_status = json.loads(row["verification_status"] or "{}")
        v_status[platform] = {"verified": verified}

        conn.execute(
            """
            UPDATE ideas
            SET verification_status = ?
            WHERE id = ?
            """,
            (json.dumps(v_status), idea_id),
        )
        conn.commit()


def approve_idea(
    idea_id: str, platform: str, verified: bool = True
) -> dict[str, Any] | None:
    """Approve or revoke a platform and keep the idea status truthful.

    Any verified platform makes the idea schedulable; clearing every verified
    platform returns it to the rewrite queue. Returns the updated row, or
    ``None`` when the idea does not exist. Raises ``ValueError`` when
    ``platform`` is not one of the idea's target platforms.
    """
    with _db_lock:
        conn = get_pool()
        row = conn.execute(
            "SELECT platforms, verification_status FROM ideas WHERE id = ?",
            (idea_id,),
        ).fetchone()
        if not row:
            return None

        targeted = json.loads(row["platforms"] or "[]")
        if platform not in targeted:
            raise ValueError(f"platform {platform!r} is not targeted by idea {idea_id}")

        v_status = json.loads(row["verification_status"] or "{}")
        v_status[platform] = {"verified": verified}
        status = (
            READY_TO_POST
            if _verified_platforms(json.dumps(v_status))
            else PENDING_REWRITE
        )
        # ``approved_at`` is the publish gate; revoking the last verified
        # platform clears it so nothing can return to the queue approved.
        if verified:
            # Keep the first approval time: re-approving is idempotent.
            approved_at = conn.execute(
                "SELECT approved_at FROM ideas WHERE id = ?", (idea_id,)
            ).fetchone()["approved_at"] or datetime.now(UTC).isoformat()
        elif status == PENDING_REWRITE:
            approved_at = None
        else:
            approved_at = conn.execute(
                "SELECT approved_at FROM ideas WHERE id = ?", (idea_id,)
            ).fetchone()["approved_at"]

        conn.execute(
            "UPDATE ideas SET verification_status = ?, status = ?, approved_at = ? "
            "WHERE id = ?",
            (json.dumps(v_status), status, approved_at, idea_id),
        )
        conn.commit()
        updated = conn.execute(
            f"SELECT {COLUMNS_STR} FROM ideas WHERE id = ?", (idea_id,)
        ).fetchone()
        return dict(updated) if updated else None


def get_ready_ideas() -> list[dict[str, Any]]:
    """Get queued ideas that have at least one verified platform."""
    with _db_lock:
        conn = get_pool()
        cursor = conn.execute(
            f"SELECT {COLUMNS_STR} FROM ideas WHERE status IN (?, ?)",
            (PENDING_REWRITE, READY_TO_POST),
        )
        results = []
        for row in cursor.fetchall():
            idea = dict(row)
            if not _verified_platforms(idea.get("verification_status")):
                continue
            if idea["status"] == PENDING_REWRITE:
                idea["status"] = READY_TO_POST
            results.append(idea)
        return results


def record_post(
    idea_id: str,
    platform: str,
    success: bool,
    error: str | None = None,
    url: str | None = None,
    content_id: str | None = None,
    observed_text: str | None = None,
    evidence_path: str | None = None,
) -> int:
    """Record exactly one posting attempt and update the retry state.

    This is the single record path shared by the scheduler loop and manual
    posting. Every attempt appends one ``post_history`` row. On success the
    idea closes as ``posted`` once every verified platform has a success row.
    On failure the attempt counter grows; reaching ``MAX_ATTEMPTS`` makes the
    idea terminally ``failed`` so it is never re-queued.

    Returns the idea's current consecutive-failure count (0 after success).
    """
    with _db_lock:
        conn = get_pool()
        now = datetime.now(UTC).isoformat()
        conn.execute(
            """
            INSERT INTO post_history (
                idea_id, platform, status, error_log, published_url,
                last_posted_at, content_id, observed_text, evidence_path
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                idea_id,
                platform,
                POSTED if success else FAILED,
                error,
                url,
                now if success else None,
                content_id,
                observed_text,
                evidence_path,
            ),
        )
        row = conn.execute(
            "SELECT status, verification_status, attempt_count FROM ideas WHERE id = ?",
            (idea_id,),
        ).fetchone()
        if row is None:
            conn.commit()
            return 0
        if success:
            verified = _verified_platforms(row["verification_status"])
            posted = {
                r["platform"]
                for r in conn.execute(
                    "SELECT DISTINCT platform FROM post_history "
                    "WHERE idea_id = ? AND status IN (?, ?)",
                    (idea_id, POSTED, PUBLISHED),
                ).fetchall()
            }
            status = POSTED if verified <= posted else READY_TO_POST
            conn.execute(
                "UPDATE ideas SET status = ?, attempt_count = 0 WHERE id = ?",
                (status, idea_id),
            )
            conn.commit()
            return 0

        attempts = int(row["attempt_count"] or 0) + 1
        if attempts >= MAX_ATTEMPTS and row["status"] != POSTED:
            conn.execute(
                "UPDATE ideas SET attempt_count = ?, last_attempt_at = ?, "
                "status = ? WHERE id = ?",
                (attempts, now, FAILED, idea_id),
            )
        else:
            conn.execute(
                "UPDATE ideas SET attempt_count = ?, last_attempt_at = ? WHERE id = ?",
                (attempts, now, idea_id),
            )
        conn.commit()
        return attempts


def has_compose_attempt(idea_id: str, platform: str, content_id: str) -> bool:
    """Return True when this exact draft was already typed for the platform."""
    with _db_lock:
        conn = get_pool()
        row = conn.execute(
            "SELECT 1 FROM post_history "
            "WHERE idea_id = ? AND platform = ? AND status = ? AND content_id = ? "
            "LIMIT 1",
            (idea_id, platform, COMPOSED, content_id),
        ).fetchone()
    return row is not None


def latest_compose_attempt(idea_id: str, platform: str) -> dict[str, Any] | None:
    """Return the newest compose attempt for one idea and platform, if any.

    Compose rows are the ones carrying a ``content_id``: they hold the text read
    back from the composer and the evidence screenshot path, which is what the
    operator inspects when a draft and the post box disagree.
    """
    with _db_lock:
        row = get_pool().execute(
            """
            SELECT id, idea_id, platform, status, error_log, content_id,
                   observed_text, evidence_path, created_at
            FROM post_history
            WHERE idea_id = ? AND platform = ? AND content_id IS NOT NULL
            ORDER BY id DESC LIMIT 1
            """,
            (idea_id, platform),
        ).fetchone()
        return dict(row) if row else None


def record_compose(
    idea_id: str,
    platform: str,
    *,
    success: bool,
    error: str | None = None,
    content_id: str | None = None,
    observed_text: str | None = None,
    evidence_path: str | None = None,
) -> int:
    """Record one compose attempt without closing or reopening the idea.

    Composing publishes nothing, so a success leaves the idea status untouched
    (an approved idea stays publishable) and resets the failure streak. A
    failure grows ``attempt_count``; only a ``ready_to_post`` idea is parked as
    ``failed`` once the retry budget is exhausted.

    Returns the idea's current consecutive-failure count (0 after success).
    """
    with _db_lock:
        conn = get_pool()
        now = datetime.now(UTC).isoformat()
        conn.execute(
            """
            INSERT INTO post_history (
                idea_id, platform, status, error_log, content_id,
                observed_text, evidence_path
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                idea_id,
                platform,
                COMPOSED if success else FAILED,
                error,
                content_id,
                observed_text,
                evidence_path,
            ),
        )
        row = conn.execute(
            "SELECT status, attempt_count FROM ideas WHERE id = ?", (idea_id,)
        ).fetchone()
        if row is None:
            conn.commit()
            return 0
        if success:
            conn.execute(
                "UPDATE ideas SET attempt_count = 0 WHERE id = ?", (idea_id,)
            )
            conn.commit()
            return 0

        attempts = int(row["attempt_count"] or 0) + 1
        if attempts >= MAX_ATTEMPTS and row["status"] == READY_TO_POST:
            conn.execute(
                "UPDATE ideas SET attempt_count = ?, last_attempt_at = ?, "
                "status = ? WHERE id = ?",
                (attempts, now, FAILED, idea_id),
            )
        else:
            conn.execute(
                "UPDATE ideas SET attempt_count = ?, last_attempt_at = ? WHERE id = ?",
                (attempts, now, idea_id),
            )
        conn.commit()
        return attempts


def mark_posted(idea_id: str, platform: str, url: str | None) -> None:
    """Record a successful post through the shared record path."""
    record_post(idea_id, platform, True, url=url)


# --- Publish transaction ----------------------------------------------------
# Unlike ``record_post`` these never touch ``attempt_count``: a publish that is
# ambiguous must not consume the compose retry budget or auto-retry.
def claim_idea_for_publish(idea_id: str) -> bool:
    """Atomically move an approved idea to ``publishing``.

    Returns ``True`` only for the caller whose ``UPDATE`` matched one row; a
    second concurrent caller gets ``False`` and must not launch a browser.
    """
    with _db_lock:
        conn = get_pool()
        cursor = conn.execute(
            "UPDATE ideas SET status = ? "
            "WHERE id = ? AND status = ? AND approved_at IS NOT NULL",
            (PUBLISHING, idea_id, READY_TO_POST),
        )
        conn.commit()
        return cursor.rowcount == 1


def start_publish_attempt(idea_id: str, platform: str, content_id: str) -> int:
    """Insert the ``attempting`` row before the browser launches."""
    with _db_lock:
        conn = get_pool()
        cursor = conn.execute(
            "INSERT INTO post_history (idea_id, platform, status, content_id) "
            "VALUES (?, ?, ?, ?)",
            (idea_id, platform, ATTEMPTING, content_id),
        )
        conn.commit()
        return int(cursor.lastrowid or 0)


def finish_publish_attempt(
    attempt_id: int,
    idea_id: str,
    status: str,
    *,
    url: str | None = None,
    observed_text: str | None = None,
    evidence_path: str | None = None,
    error: str | None = None,
) -> None:
    """Close one attempt and park the idea in its outcome status.

    ``status`` is an idea status: ``published``, ``needs_review`` or
    ``needs_auth``. Only ``published`` closes the idea; the others leave it
    parked for the operator.
    """
    with _db_lock:
        conn = get_pool()
        now = datetime.now(UTC).isoformat()
        conn.execute(
            "UPDATE post_history SET status = ?, published_url = ?, "
            "observed_text = ?, evidence_path = ?, error_log = ?, "
            "last_posted_at = ? WHERE id = ?",
            (
                status,
                url,
                observed_text,
                evidence_path,
                error,
                now if status == PUBLISHED else None,
                attempt_id,
            ),
        )
        if status == PUBLISHED:
            conn.execute(
                "UPDATE ideas SET status = ?, attempt_count = 0 WHERE id = ?",
                (PUBLISHED, idea_id),
            )
        else:
            conn.execute(
                "UPDATE ideas SET status = ? WHERE id = ? AND status = ?",
                (status, idea_id, PUBLISHING),
            )
        conn.commit()


def release_claim(idea_id: str, status: str = NEEDS_REVIEW) -> None:
    """Release a claim that never reached a closed attempt."""
    with _db_lock:
        conn = get_pool()
        conn.execute(
            "UPDATE ideas SET status = ? WHERE id = ? AND status = ?",
            (status, idea_id, PUBLISHING),
        )
        conn.commit()


def get_post_history(idea_id: str) -> list[dict[str, Any]]:
    """Return every recorded attempt for an idea, newest first."""
    with _db_lock:
        conn = get_pool()
        rows = conn.execute(
            """
            SELECT id, idea_id, platform, status, error_log, published_url,
                   execution_duration, last_posted_at, content_id,
                   observed_text, evidence_path, created_at
            FROM post_history
            WHERE idea_id = ?
            ORDER BY id DESC
            """,
            (idea_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def latest_posts_for_ideas(
    idea_ids: list[str],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Return each idea's newest attempt per platform, keyed by idea and platform."""
    if not idea_ids:
        return {}
    placeholders = ",".join("?" for _ in idea_ids)
    with _db_lock:
        rows = get_pool().execute(
            f"""
            SELECT p.idea_id, p.platform, p.status, p.error_log, p.created_at
            FROM post_history p
            JOIN (
                SELECT MAX(id) AS id FROM post_history
                WHERE idea_id IN ({placeholders})
                GROUP BY idea_id, platform
            ) newest ON newest.id = p.id
            """,
            idea_ids,
        ).fetchall()
    result: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        result.setdefault(row["idea_id"], {})[row["platform"]] = {
            "status": row["status"],
            "error_log": row["error_log"],
            "created_at": row["created_at"],
        }
    return result


# --- Connections: the session-plane roster ----------------------------------
# ``status`` is a cache of the last derived value; the authoritative status is
# derived from ``<profile>/session.json`` by ``browser.session`` on every read.
def upsert_connection(
    platform: str,
    profile_path: str,
    status: str = "uninitialized",
    last_check: str | None = None,
) -> None:
    """Create or update one platform's connection record."""
    with _db_lock:
        conn = get_pool()
        conn.execute(
            """
            INSERT INTO connections (platform, profile_path, status, last_check)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(platform) DO UPDATE SET
                profile_path = excluded.profile_path,
                status = excluded.status,
                last_check = excluded.last_check
            """,
            (platform, profile_path, status, last_check),
        )
        conn.commit()


def get_connection(platform: str) -> dict[str, Any] | None:
    """Return one platform's connection record, or ``None``."""
    with _db_lock:
        row = get_pool().execute(
            "SELECT platform, profile_path, status, last_check "
            "FROM connections WHERE platform = ?",
            (platform,),
        ).fetchone()
        return dict(row) if row else None


def list_connections() -> list[dict[str, Any]]:
    """Return every connection record ordered by platform."""
    with _db_lock:
        rows = get_pool().execute(
            "SELECT platform, profile_path, status, last_check "
            "FROM connections ORDER BY platform"
        ).fetchall()
        return [dict(row) for row in rows]


def delete_connection(platform: str) -> None:
    """Forget one platform's connection record."""
    with _db_lock:
        conn = get_pool()
        conn.execute("DELETE FROM connections WHERE platform = ?", (platform,))
        conn.commit()


# --- Contents: one draft per idea, platform and spec ------------------------
def _spec_number(spec_id: str) -> int:
    """Return the integer part of a ``v<N>`` spec id (0 when unparsable)."""
    digits = spec_id[1:] if spec_id.startswith("v") else spec_id
    return int(digits) if digits.isdigit() else 0


def save_content(
    idea_id: str,
    platform: str,
    body: str,
    spec_id: str | None = None,
    provider: str = "template",
    model: str = "v1",
) -> dict[str, Any]:
    """Append one draft row and return it.

    Rows are never mutated: an edit passes no ``spec_id`` and gets the next
    ``v<N>`` for that idea and platform, so every draft stays traceable. An
    edit of an already-stored draft revokes approval: every earlier row for the
    pair loses ``approved_at`` and ``paused_at``, because the operator approved
    different text. Creating the first draft does not revoke.
    """
    with _db_lock:
        conn = get_pool()
        replaced = (
            conn.execute(
                "SELECT 1 FROM contents WHERE idea_id = ? AND platform = ? LIMIT 1",
                (idea_id, platform),
            ).fetchone()
            is not None
        )
        if spec_id is None:
            numbers = [
                _spec_number(row["spec_id"])
                for row in conn.execute(
                    "SELECT spec_id FROM contents WHERE idea_id = ? AND platform = ?",
                    (idea_id, platform),
                ).fetchall()
            ]
            spec_id = f"v{max(numbers, default=0) + 1}"
        content_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO contents (
                id, idea_id, platform, spec_id, provider, model, body
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (content_id, idea_id, platform, spec_id, provider, model, body),
        )
        if replaced:
            conn.execute(
                "UPDATE contents SET approved_at = NULL, paused_at = NULL "
                "WHERE idea_id = ? AND platform = ?",
                (idea_id, platform),
            )
            conn.execute(
                "UPDATE ideas SET status = ?, approved_at = NULL "
                "WHERE id = ? AND status = ?",
                (PENDING_REWRITE, idea_id, READY_TO_POST),
            )
        conn.commit()
        return {
            "id": content_id,
            "idea_id": idea_id,
            "platform": platform,
            "spec_id": spec_id,
            "provider": provider,
            "model": model,
            "body": body,
            "approved_at": None,
            "paused_at": None,
        }


def get_contents(idea_id: str) -> list[dict[str, Any]]:
    """Return every draft for an idea, oldest spec first."""
    with _db_lock:
        rows = get_pool().execute(
            """
            SELECT id, idea_id, platform, spec_id, provider, model, body,
                   approved_at, paused_at, created_at
            FROM contents WHERE idea_id = ?
            """,
            (idea_id,),
        ).fetchall()
        return sorted(
            (dict(row) for row in rows),
            key=lambda row: (row["platform"], _spec_number(row["spec_id"])),
        )


def list_contents(
    *,
    latest_only: bool = False,
    q: str | None = None,
    platform: str | None = None,
    status: str | None = None,
    limit: int | None = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return drafts for the Contents page, newest spec per row.

    ``status`` filters on the derived draft state: ``draft`` (never approved),
    ``approved`` (approved and running) or ``paused``. ``latest_only`` keeps
    just the highest spec per idea/platform before the status filter applies.
    """
    inner: list[str] = []
    params: list[Any] = []
    if q:
        needle = f"%{q}%"
        inner.append(
            "(c.body LIKE ? OR i.topic LIKE ? OR c.idea_id LIKE ?)"
        )
        params.extend([needle, needle, needle])
    if platform:
        inner.append("c.platform = ?")
        params.append(platform)
    inner_where = f"WHERE {' AND '.join(inner)}" if inner else ""

    outer: list[str] = []
    if status == "draft":
        outer.append("approved_at IS NULL")
    elif status == "approved":
        outer.append("approved_at IS NOT NULL AND paused_at IS NULL")
    elif status == "paused":
        outer.append("paused_at IS NOT NULL")
    if latest_only:
        outer.append("rank = 1")
    outer_where = f"WHERE {' AND '.join(outer)}" if outer else ""

    safe_limit = max(0, min(limit, 500)) if limit is not None else None
    limit_sql = (
        f" LIMIT {safe_limit} OFFSET {max(0, offset)}"
        if safe_limit is not None
        else ""
    )
    sql = f"""
        WITH ranked AS (
            SELECT c.id, c.idea_id, c.platform, c.spec_id, c.provider,
                   c.model, c.body, c.approved_at, c.paused_at, c.created_at,
                   i.topic AS idea_topic,
                   CASE WHEN c.paused_at IS NOT NULL THEN 'paused'
                        WHEN c.approved_at IS NOT NULL THEN 'approved'
                        ELSE 'draft' END AS draft_status,
                   ROW_NUMBER() OVER (
                       PARTITION BY c.idea_id, c.platform
                       ORDER BY CAST(SUBSTR(c.spec_id, 2) AS INTEGER) DESC
                   ) AS rank
            FROM contents c
            LEFT JOIN ideas i ON i.id = c.idea_id
            {inner_where}
        )
        SELECT id, idea_id, idea_topic, platform, spec_id, provider, model,
               body, approved_at, paused_at, created_at, draft_status,
               (rank = 1) AS is_latest
        FROM ranked
        {outer_where}
        ORDER BY idea_topic COLLATE NOCASE, platform, rank DESC
        {limit_sql}
    """
    with _db_lock:
        rows = get_pool().execute(sql, params).fetchall()
        return [
            {**dict(row), "is_latest": bool(row["is_latest"])}
            for row in rows
        ]


def latest_content(idea_id: str, platform: str) -> dict[str, Any] | None:
    """Return the newest draft for one idea and platform."""
    with _db_lock:
        rows = get_pool().execute(
            """
            SELECT id, idea_id, platform, spec_id, provider, model, body,
                   approved_at, paused_at, created_at
            FROM contents WHERE idea_id = ? AND platform = ?
            """,
            (idea_id, platform),
        ).fetchall()
        if not rows:
            return None
        return max(
            (dict(row) for row in rows),
            key=lambda row: _spec_number(row["spec_id"]),
        )


def get_content(content_id: str) -> dict[str, Any] | None:
    """Return one draft row, or ``None``."""
    with _db_lock:
        row = get_pool().execute(
            """
            SELECT id, idea_id, platform, spec_id, provider, model, body,
                   approved_at, paused_at, created_at
            FROM contents WHERE id = ?
            """,
            (content_id,),
        ).fetchone()
        return dict(row) if row else None


def approve_content(content_id: str) -> dict[str, Any] | None:
    """Approve exactly one draft row; return ``None`` when it does not exist.

    Approval is the publishing gate from M21 onward: it names the row, not the
    idea, so later text cannot inherit it.
    """
    with _db_lock:
        conn = get_pool()
        cursor = conn.execute(
            "UPDATE contents SET approved_at = CURRENT_TIMESTAMP, paused_at = NULL "
            "WHERE id = ?",
            (content_id,),
        )
        conn.commit()
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            """
            SELECT id, idea_id, platform, spec_id, provider, model, body,
                   approved_at, paused_at, created_at
            FROM contents WHERE id = ?
            """,
            (content_id,),
        ).fetchone()
        return dict(row) if row else None


def pause_content(content_id: str) -> dict[str, Any] | None:
    """Pause an approved draft; ``ValueError`` when it is not approved."""
    with _db_lock:
        conn = get_pool()
        row = conn.execute(
            "SELECT approved_at FROM contents WHERE id = ?", (content_id,)
        ).fetchone()
        if row is None:
            return None
        if row["approved_at"] is None:
            raise ValueError("content must be approved before it can be paused")
        conn.execute(
            "UPDATE contents SET paused_at = CURRENT_TIMESTAMP WHERE id = ?",
            (content_id,),
        )
        conn.commit()
        return get_content(content_id)


def resume_content(content_id: str) -> dict[str, Any] | None:
    """Resume a paused draft; ``ValueError`` when it is not approved."""
    with _db_lock:
        conn = get_pool()
        row = conn.execute(
            "SELECT approved_at FROM contents WHERE id = ?", (content_id,)
        ).fetchone()
        if row is None:
            return None
        if row["approved_at"] is None:
            raise ValueError("content must be approved before it can be resumed")
        conn.execute(
            "UPDATE contents SET paused_at = NULL WHERE id = ?", (content_id,)
        )
        conn.commit()
        return get_content(content_id)


# --- Async façade wrapper ---------------------------------------------------
# Callers that `await` these (scheduler.py, tests) get a coroutine; callers
# that do not (run_manual.py) can call the sync originals above directly.
def _to_async[**P, R](fn: Callable[P, R]) -> Callable[P, Awaitable[R]]:
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        return fn(*args, **kwargs)

    wrapper.__name__ = getattr(fn, "__name__", "wrapper")
    wrapper.__doc__ = getattr(fn, "__doc__", None)
    return wrapper


async_store_idea = _to_async(store_idea)
async_get_idea = _to_async(get_idea)
async_update_idea_status = _to_async(update_idea_status)
async_set_verification = _to_async(set_verification)
async_approve_idea = _to_async(approve_idea)
async_get_ready_ideas = _to_async(get_ready_ideas)
async_record_post = _to_async(record_post)
async_record_compose = _to_async(record_compose)
async_has_compose_attempt = _to_async(has_compose_attempt)
async_latest_compose_attempt = _to_async(latest_compose_attempt)
async_mark_posted = _to_async(mark_posted)
async_claim_idea_for_publish = _to_async(claim_idea_for_publish)
async_start_publish_attempt = _to_async(start_publish_attempt)
async_finish_publish_attempt = _to_async(finish_publish_attempt)
async_release_claim = _to_async(release_claim)
async_get_ideas_by_status = _to_async(get_ideas_by_status)
async_get_post_history = _to_async(get_post_history)
async_latest_posts_for_ideas = _to_async(latest_posts_for_ideas)
async_init_db = _to_async(init_db)
async_list_connections = _to_async(list_connections)
async_list_contents = _to_async(list_contents)
async_get_contents = _to_async(get_contents)
async_get_content = _to_async(get_content)
async_save_content = _to_async(save_content)
async_approve_content = _to_async(approve_content)
async_pause_content = _to_async(pause_content)
async_resume_content = _to_async(resume_content)
async_upsert_imported_idea = _to_async(upsert_imported_idea)


def _rebuild_post_history_without_unique(conn: sqlite3.Connection) -> None:
    """Drop the legacy ``UNIQUE (idea_id, platform)`` so attempts append.

    Older databases only kept the latest row per platform; the current model
    records every attempt. SQLite cannot drop a table-level unique constraint,
    so rebuild and copy the existing history when the index is present.
    """
    for index in conn.execute("PRAGMA index_list(post_history)").fetchall():
        # A partial index (e.g. ``ux_post_history_published``) has the same
        # column list but a WHERE clause; rebuilding on it would drop it and
        # needlessly copy the table.
        if index["partial"]:
            continue
        if not index["unique"]:
            continue
        columns = [
            row["name"]
            for row in conn.execute(f"PRAGMA index_info('{index['name']}')").fetchall()
        ]
        if columns != ["idea_id", "platform"]:
            continue
        conn.execute("ALTER TABLE post_history RENAME TO post_history_legacy")
        conn.execute(_post_history_ddl())
        conn.execute(
            """
            INSERT INTO post_history (
                idea_id, platform, status, error_log, published_url,
                execution_duration, last_posted_at, content_id,
                observed_text, evidence_path, created_at
            )
            SELECT idea_id, platform, status, error_log, published_url,
                   execution_duration, last_posted_at, content_id,
                   observed_text, evidence_path, created_at
            FROM post_history_legacy
            """
        )
        conn.execute("DROP TABLE post_history_legacy")
        return


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Add new columns to existing tables if they don't exist yet."""
    columns = {
        "ideas": [
            "attempt_count INTEGER DEFAULT 0",
            "last_attempt_at TIMESTAMP",
            "execution_duration REAL",
            "last_posted_at TIMESTAMP",
            "duration_days INTEGER DEFAULT NULL",
            "post_count INTEGER DEFAULT 0",
            "approved_at TIMESTAMP",
        ],
        "contents": [
            "approved_at TIMESTAMP",
            "paused_at TIMESTAMP",
        ],
        "post_history": [
            "execution_duration REAL",
            "last_posted_at TIMESTAMP",
            "content_id TEXT",
            "observed_text TEXT",
            "evidence_path TEXT",
        ],
    }
    for table, cols in columns.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for col_def in cols:
            col_name = col_def.split()[0]
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
    # Columns must exist before the legacy rebuild: it copies them.
    _rebuild_post_history_without_unique(conn)
    # Created after the legacy rebuild so the partial index is never mistaken
    # for the old table-level UNIQUE and dropped.
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_post_history_published "
        "ON post_history(idea_id, platform) WHERE status = 'published'"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS ix_ideas_due ON ideas(status, scheduled_at)"
    )
    _migrate_legacy_platform_tables(conn)


def _migrate_legacy_platform_tables(conn: sqlite3.Connection) -> None:
    """Fold ``platform_health`` into ``connections`` and drop the legacy tables.

    ``platforms`` and ``platform_health`` were replaced by ``connections``
    (M18S2); existing health rows become uninitialized connections so the
    roster is not silently empty after upgrading.
    """
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    if "platform_health" in tables:
        rows = conn.execute(
            "SELECT platform_name, last_check FROM platform_health"
        ).fetchall()
        for platform_name, last_check in rows:
            conn.execute(
                """
                INSERT OR IGNORE INTO connections (
                    platform, profile_path, status, last_check
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    platform_name,
                    str(settings.profile_dir(platform_name)),
                    UNINITIALIZED,
                    last_check,
                ),
            )
        conn.execute("DROP TABLE platform_health")
    if "platforms" in tables:
        conn.execute("DROP TABLE platforms")
    for platform in PLATFORMS:
        profile_dir = settings.profile_dir(platform)
        conn.execute(
            """
            INSERT OR IGNORE INTO connections (platform, profile_path, status)
            VALUES (?, ?, ?)
            """,
            (platform, str(profile_dir), connection_status(profile_dir)),
        )
