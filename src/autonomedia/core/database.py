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

from autonomedia.core.config import settings
from autonomedia.core.status import (
    FAILED,
    PENDING_REWRITE,
    POSTED,
    PUBLISHED,
    READY_TO_POST,
)

__all__ = [
    "INIT_SCHEMA",
    "close_connection",
    "approve_idea",
    "async_approve_idea",
    "async_get_idea",
    "async_get_ideas_by_status",
    "async_get_post_history",
    "async_get_ready_ideas",
    "async_init_db",
    "async_mark_posted",
    "async_record_post",
    "async_set_verification",
    "async_store_idea",
    "async_update_idea_status",
    "get_idea",
    "get_ideas_by_status",
    "get_post_history",
    "get_pool",
    "get_ready_ideas",
    "init_db",
    "mark_posted",
    "record_post",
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
    "error_log, metadata, attempt_count, last_attempt_at"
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
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    cooldown_hours REAL DEFAULT 168
);

__POST_HISTORY_DDL__

CREATE TABLE IF NOT EXISTS platform_health (
    platform_name TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'healthy',
    last_check TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    failure_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS platforms (
    name TEXT PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    is_paused INTEGER NOT NULL DEFAULT 0,
    last_checked TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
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
) -> list[dict[str, Any]]:
    """Return ideas, optionally filtered by ``status``.

    Rows are returned using ``COLUMNS_STR`` so the shape matches
    ``get_idea`` and ``get_ready_ideas``.
    """
    with _db_lock:
        conn = get_pool()
        if status is None:
            rows = conn.execute(f"SELECT {COLUMNS_STR} FROM ideas").fetchall()
        else:
            rows = conn.execute(
                f"SELECT {COLUMNS_STR} FROM ideas WHERE status = ?",
                (status,),
            ).fetchall()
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

        conn.execute(
            "UPDATE ideas SET verification_status = ?, status = ? WHERE id = ?",
            (json.dumps(v_status), status, idea_id),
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
                idea_id, platform, status, error_log, published_url, last_posted_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                idea_id,
                platform,
                POSTED if success else FAILED,
                error,
                url,
                now if success else None,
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


def mark_posted(idea_id: str, platform: str, url: str | None) -> None:
    """Record a successful post through the shared record path."""
    record_post(idea_id, platform, True, url=url)


def get_post_history(idea_id: str) -> list[dict[str, Any]]:
    """Return every recorded attempt for an idea, newest first."""
    with _db_lock:
        conn = get_pool()
        rows = conn.execute(
            """
            SELECT id, idea_id, platform, status, error_log, published_url,
                   execution_duration, last_posted_at, created_at
            FROM post_history
            WHERE idea_id = ?
            ORDER BY id DESC
            """,
            (idea_id,),
        ).fetchall()
        return [dict(row) for row in rows]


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
async_mark_posted = _to_async(mark_posted)
async_get_ideas_by_status = _to_async(get_ideas_by_status)
async_get_post_history = _to_async(get_post_history)
async_init_db = _to_async(init_db)


def _rebuild_post_history_without_unique(conn: sqlite3.Connection) -> None:
    """Drop the legacy ``UNIQUE (idea_id, platform)`` so attempts append.

    Older databases only kept the latest row per platform; the current model
    records every attempt. SQLite cannot drop a table-level unique constraint,
    so rebuild and copy the existing history when the index is present.
    """
    for index in conn.execute("PRAGMA index_list(post_history)").fetchall():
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
                execution_duration, last_posted_at, created_at
            )
            SELECT idea_id, platform, status, error_log, published_url,
                   execution_duration, last_posted_at, created_at
            FROM post_history_legacy
            """
        )
        conn.execute("DROP TABLE post_history_legacy")
        return


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Add new columns to existing tables if they don't exist yet."""
    _rebuild_post_history_without_unique(conn)
    columns = {
        "ideas": [
            "attempt_count INTEGER DEFAULT 0",
            "last_attempt_at TIMESTAMP",
            "execution_duration REAL",
            "last_posted_at TIMESTAMP",
            "duration_days INTEGER DEFAULT NULL",
            "post_count INTEGER DEFAULT 0",
        ],
        "post_history": [
            "execution_duration REAL",
            "last_posted_at TIMESTAMP",
        ],
    }
    for table, cols in columns.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for col_def in cols:
            col_name = col_def.split()[0]
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
