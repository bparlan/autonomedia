"""Ideas router for creating content ideas via API."""

import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from autonomedia.core.database import (
    async_approve_idea,
    async_get_idea,
    async_get_ideas_by_status,
    async_get_post_history,
    async_init_db,
    async_store_idea,
)
from autonomedia.core.status import PENDING_REWRITE

logger = logging.getLogger("api_ideas")

router = APIRouter(prefix="/ideas", tags=["ideas"])


class IdeaCreate(BaseModel):
    topic: str
    content: str
    platforms: list[str] | None = None


class PlatformApproval(BaseModel):
    platform: str
    verified: bool = True


def _serialize_idea(idea: dict[str, Any]) -> dict[str, Any]:
    """Decode the JSON-encoded columns so clients get usable types."""
    return {
        **idea,
        "platforms": json.loads(idea.get("platforms") or "[]"),
        "verification_status": json.loads(idea.get("verification_status") or "{}"),
    }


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
    ideas = await async_get_ideas_by_status(status)
    return [_serialize_idea(idea) for idea in ideas]


@router.get("/{idea_id}/posts")
async def list_post_history(idea_id: str) -> dict[str, Any]:
    """Return every recorded posting attempt for an idea, newest first."""
    await async_init_db()
    if await async_get_idea(idea_id) is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    return {"idea_id": idea_id, "posts": await async_get_post_history(idea_id)}


@router.post("/{idea_id}/approve")
async def approve_platform(
    idea_id: str, payload: PlatformApproval
) -> dict[str, Any]:
    """Approve or revoke a platform for an idea.

    Any verified platform makes the idea schedulable; revoking the last one
    returns it to the rewrite queue. Unknown platforms are rejected.
    """
    await async_init_db()
    try:
        idea = await async_approve_idea(
            idea_id, payload.platform, payload.verified
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")

    logger.info(
        f"Set {payload.platform} verification to {payload.verified} "
        f"for idea {idea_id}; status {idea['status']}"
    )
    return _serialize_idea(idea)
