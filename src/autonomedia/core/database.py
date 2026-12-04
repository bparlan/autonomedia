"""Async/Sync database operations for the minimal posting system using SQLite."""

import json
import sqlite3
import uuid
from typing import Any

from src.autonomedia.database.schema import INIT_SCHEMA

__all__ = [
    "DatabaseClient",
    "INIT_SCHEMA",
    "get_idea",
    "get_pool",
    "get_ready_ideas",
    "init_db",
    "mark_posted",
    "record_post",
    "set_verification",
    "store_idea",
    "update_idea_status",
]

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
            cls._conn = sqlite3.connect(db_path)
            cls._conn.row_factory = sqlite3.Row
            cls._conn.execute("PRAGMA foreign_keys = ON")
            cursor = cls._conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name='ideas';"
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
    conn = get_pool()
    conn.executescript(INIT_SCHEMA)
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
    conn = get_pool()
    conn.execute(
        """
        INSERT INTO ideas (
            id, topic, base_content, platforms, cooldown_hours, type, status
        )
        VALUES (?, ?, ?, ?, ?, 'idea', 'pending_rewrite')
        """,
        (idea_id, topic, base_content, json.dumps(platforms), cooldown_hours),
    )
    conn.commit()
    return idea_id


def get_idea(idea_id: str) -> dict[str, Any] | None:
    """Retrieve idea by ID."""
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


def update_idea_status(
    idea_id: str, status: str, verification_status: dict | None = None
) -> None:
    """Update idea status and optionally verification_status."""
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
    conn = get_pool()
    cursor = conn.execute(
        f"""
        SELECT {COLUMNS_STR}
        FROM ideas
        WHERE status = 'pending_rewrite' OR status = 'ready_to_post'
        """
    )
    rows = cursor.fetchall()
    results = []
    for row in rows:
        idea = dict(row)
        v_status = json.loads(idea.get("verification_status") or "{}")
        if any(v_status.values()) and idea["status"] == "pending_rewrite":
            idea["status"] = "ready_to_post"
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
    conn = get_pool()
    conn.execute(
        """
        INSERT INTO post_history (
            idea_id, platform, status, error_log, published_url
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (idea_id, platform, "success" if success else "failed", error, url),
    )
    conn.commit()


def mark_posted(idea_id: str, platform: str, url: str) -> None:
    """Mark an idea as posted for a platform."""
    conn = get_pool()
    conn.execute(
        """
        UPDATE ideas
        SET status = 'posted'
        WHERE id = ?
        """,
        (idea_id,),
    )
    conn.execute(
        """
        INSERT INTO post_history (
            idea_id, platform, status, published_url
        )
        VALUES (?, ?, 'posted', ?)
        ON CONFLICT(idea_id, platform)
        DO UPDATE SET status = 'posted', published_url = ?
        """,
        (idea_id, platform, url, url),
    )
    conn.commit()
