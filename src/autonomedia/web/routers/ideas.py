"""Ideas router for creating content ideas via API."""
import logging
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from src.autonomedia.core.database import (
    PENDING_REWRITE,
    async_init_db,
    async_store_idea,
)

logger = logging.getLogger("api_ideas")

router = APIRouter(prefix="/ideas", tags=["ideas"])


class IdeaCreate(BaseModel):
    topic: str
    content: str
    platforms: list[str] | None = None


@router.post("")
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
