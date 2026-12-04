"""Async/Sync database operations for the minimal posting system using SQLite."""
import asyncpg

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import sqlite3
import uuid


from src.autonomedia.database.client import DatabaseClient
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

async def get_pool() -> asyncpg.Pool:
    return await DatabaseClient.get_pool()


async def init_db() -> asyncpg.Pool:
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(INIT_SCHEMA)
    return pool

async def store_idea(topic: str, base_content: str, platforms: List[str], cooldown_hours: float = 168) -> str:
    """Store a new idea and return its ID."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        idea_id = str(uuid.uuid4())
        await conn.execute(
            """
            INSERT INTO content (id, topic, base_content, platforms, cooldown_hours, type, status)
            VALUES ($1, $2, $3, $4, $5, 'idea', 'pending_rewrite')
            """,
            idea_id,
            topic,
            base_content,
            json.dumps(platforms),
            cooldown_hours,
        )
        VALUES (?, ?, ?, ?, ?, 'idea', 'pending_rewrite')
        """,
        (idea_id, topic, base_content, json.dumps(platforms), cooldown_hours),
    )
    conn.commit()
    return idea_id


async def get_idea(idea_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve idea by ID."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, topic, base_content, status, platforms, verification_status,
                   created_at, cooldown_hours, type, source_idea, link_url, batch_id,
                   hashtags, mentions, ai_rewrites, prepared_content, scheduled_at,
                   error_log, metadata
            FROM content
            WHERE id = $1
            """,
            idea_id,
        )
        if not row:
            return None
        return dict(row)

async def update_idea_status(idea_id: str, status: str, verification_status: Optional[Dict] = None) -> None:
    """Update idea status and optionally verification_status."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        if verification_status is not None:
            await conn.execute(
                """
                UPDATE content
                SET status = $2, verification_status = $3
                WHERE id = $1
                """,
                idea_id,
                status,
                json.dumps(verification_status),
            )
        else:
            await conn.execute(
                """
                UPDATE content
                SET status = $2
                WHERE id = $1
                """,
                idea_id,
                status,
            )

async def set_verification(idea_id: str, platform: str, verified: bool, verified_at: Optional[datetime] = None) -> None:
    """Set verification status for a platform."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        raw = await conn.fetchval(
            "SELECT verification_status FROM content WHERE id = $1", idea_id
        )
        current = json.loads(raw) if raw else {}
        current[platform] = {
            "verified": verified,
            "verified_at": verified_at.isoformat() if verified_at else None,
        }
        await conn.execute(
            "UPDATE content SET verification_status = $2 WHERE id = $1",
            idea_id,
            json.dumps(current),
        )
        if verified:
            await conn.execute(
                """
                UPDATE content
                SET status = 'ready_to_post'
                WHERE id = $1 AND status = 'pending_rewrite'
                """,
                idea_id,
            )


async def get_ready_ideas() -> List[Dict[str, Any]]:
    """Get ideas that are ready_to_post (at least one platform verified)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, topic, base_content, platforms, verification_status, cooldown_hours
            FROM content
            WHERE status = 'ready_to_post'
            """
        )
        ideas = []
        for row in rows:
            verifications = (
                json.loads(row["verification_status"])
                if row["verification_status"]
                else {}
            )
            if any(v.get("verified", False) for v in verifications.values()):
                ideas.append(dict(row))
        return ideas

async def record_post(idea_id: str, platform: str, success: bool, url: Optional[str] = None, error: Optional[str] = None) -> None:
    """Record a posting attempt."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO post_history (content_id, platform, status, error_log, published_url)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (content_id, platform) DO UPDATE
            SET status = EXCLUDED.status,
                error_log = EXCLUDED.error_log,
                published_url = EXCLUDED.published_url
            """,
            idea_id,
            platform,
            "success" if success else "failed",
            error,
            url,
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (idea_id, platform, "success" if success else "failed", error, url),
    )
    conn.commit()


async def mark_posted(idea_id: str, platform: str, url: str) -> None:
    """Mark an idea as posted for a platform (update cooldown)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE content SET status = 'posted' WHERE id = $1",
            idea_id,
        )
        await conn.execute(
            """
            INSERT INTO post_history (content_id, platform, status, published_url)
            VALUES ($1, $2, 'posted', $3)
            ON CONFLICT (content_id, platform) DO UPDATE
            SET status = 'posted', published_url = EXCLUDED.published_url
            """,
            idea_id,
            platform,
            url,
        )
