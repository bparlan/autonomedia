"""Ideas router for creating content ideas via API."""

import logging
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from src.autonomedia.core.database import (
    async_get_ideas_by_status,
    async_init_db,
    async_store_idea,
)
from src.autonomedia.core.status import PENDING_REWRITE

logger = logging.getLogger("api_ideas")

router = APIRouter(prefix="/ideas", tags=["ideas"])


class IdeaCreate(BaseModel):
    topic: str
    content: str
    platforms: list[str] | None = None


@router.post("", status_code=201)
async def create_idea(payload: IdeaCreate) -> dict[str, Any]:
    """Create a new content idea with status pending_rewrite."""
    await async_init_db()

    target_platforms = payload.platforms or ["mastodon"]

    idea_id = await async_store_idea(
        topic=payload.topic,
        base_content=payload.content,
        platforms=target_platforms,
    )

    logger.info(f"Created idea {idea_id} with status {PENDING_REWRITE}")

    return {
        "idea_id": idea_id,
        "topic": payload.topic,
        "status": PENDING_REWRITE,
        "platforms": target_platforms,
    }


@router.get("")
async def list_ideas(status: str | None = None) -> list[dict[str, Any]]:
    """Return ideas, optionally filtered by ``status`` query param.

    ``status`` matches the canonical status constants (e.g.
    ``pending_rewrite``). If omitted, all ideas are returned.
    """
    await async_init_db()
    return await async_get_ideas_by_status(status)
