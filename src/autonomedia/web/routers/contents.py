"""Contents router: reviewable per-platform drafts."""

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from autonomedia.core.config import PLATFORMS
from autonomedia.core.database import (
    async_get_contents,
    async_get_idea,
    async_list_contents,
    async_save_content,
)

router = APIRouter(prefix="/contents", tags=["contents"])


class ContentEdit(BaseModel):
    body: str


@router.get("")
async def list_contents(idea_id: str | None = None) -> list[dict[str, Any]]:
    """Return drafts for one idea, or every draft when no idea is given."""
    if idea_id:
        return await async_get_contents(idea_id)
    return await async_list_contents()


@router.put("/{idea_id}/{platform}")
async def edit_content(
    idea_id: str, platform: str, payload: ContentEdit
) -> dict[str, Any]:
    """Store an operator edit as a new draft row with the next spec id."""
    body = payload.body.strip()
    if not body:
        raise HTTPException(status_code=422, detail="body must not be empty")
    if platform not in PLATFORMS:
        raise HTTPException(status_code=404, detail=f"unknown platform: {platform}")
    if await async_get_idea(idea_id) is None:
        raise HTTPException(status_code=404, detail=f"unknown idea: {idea_id}")
    return await async_save_content(idea_id, platform, body)
