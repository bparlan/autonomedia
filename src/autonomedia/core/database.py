"""Async/Sync database operations for the minimal posting system using SQLite."""

import json
import sqlite3
import threading
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from src.autonomedia.core.status import (
    FAILED,
    PENDING_REWRITE,
    POSTED,
    PUBLISHED,
    READY_TO_POST,
)
from src.autonomedia.database.schema import INIT_SCHEMA

__all__ = [
    "DatabaseClient",
    "INIT_SCHEMA",
    "async_get_idea",
    "async_get_ideas_by_status",
    "async_get_ready_ideas",
    "async_init_db",
    "async_mark_posted",
    "async_record_post",
    "async_set_verification",
    "async_store_idea",
    "async_update_idea_status",
    "get_idea",
    "get_ideas_by_status",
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
    "error_log, metadata"
)


class DatabaseClient:
    _conn: sqlite3.Connection | None = None

    @classmethod
    def get_pool(cls) -> sqlite3.Connection:
        if cls._conn is None:
            db_path = "autonomedia.db"
            cls._conn = sqlite3.connect(db_path, check_same_thread=False)
            cls._conn.row_factory = sqlite3.Row
            cls._conn.execute("PRAGMA foreign_keys = ON")
            cursor = cls._conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='ideas';"
            )
            if not cursor.fetchone():
                cursor.executescript(INIT_SCHEMA)
            cls._conn.commit()
        return cls._conn

    @classmethod
    def close(cls) -> None:
        if cls._conn is not None:
            cls._conn.close()
            cls._conn = None


def get_pool() -> sqlite3.Connection:
    return DatabaseClient.get_pool()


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
        v_status[platform] = verified

        conn.execute(
            """
            UPDATE ideas
            SET verification_status = ?
            WHERE id = ?
            """,
            (json.dumps(v_status), idea_id),
        )
        conn.commit()


def get_ready_ideas() -> list[dict[str, Any]]:
    """Get ideas that are ready_to_post (at least one platform verified)."""
    with _db_lock:
        conn = get_pool()
        cursor = conn.execute(
            f"""
            SELECT {COLUMNS_STR}
            FROM ideas
            WHERE status = {PENDING_REWRITE!r} OR status = {READY_TO_POST!r}
            """
        )
        rows = cursor.fetchall()
        results = []
        for row in rows:
            idea = dict(row)
            v_status = json.loads(idea.get("verification_status") or "{}")
            if any(v_status.values()) and idea["status"] == PENDING_REWRITE:
                idea["status"] = READY_TO_POST
            results.append(idea)
        return results


def record_post(
    idea_id: str,
    platform: str,
    success: bool,
    error: str | None = None,
    url: str | None = None,
) -> None:
    """Record a posting attempt."""
    with _db_lock:
        conn = get_pool()
        conn.execute(
            """
            INSERT INTO post_history (
                idea_id, platform, status, error_log, published_url
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (idea_id, platform, PUBLISHED if success else FAILED, error, url),
        )
        conn.commit()


def mark_posted(idea_id: str, platform: str, url: str | None) -> None:
    """Mark an idea as posted for a platform."""
    with _db_lock:
        conn = get_pool()
        conn.execute(
            """
            UPDATE ideas
            SET status = ?
            WHERE id = ?
            """,
            (POSTED, idea_id),
        )
        conn.execute(
            """
            INSERT INTO post_history (
                idea_id, platform, status, published_url
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(idea_id, platform)
            DO UPDATE SET status = excluded.status,
                          published_url = excluded.published_url
            """,
            (idea_id, platform, POSTED, url),
        )
        conn.commit()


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
async_get_ready_ideas = _to_async(get_ready_ideas)
async_record_post = _to_async(record_post)
async_mark_posted = _to_async(mark_posted)
async_get_ideas_by_status = _to_async(get_ideas_by_status)
async_init_db = _to_async(init_db)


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
        ],
    }
    for table, cols in columns.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for col_def in cols:
            col_name = col_def.split()[0]
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
