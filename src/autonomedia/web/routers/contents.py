"""Contents router: reviewable per-platform drafts."""

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from autonomedia.content.brands import unresolved_warnings
from autonomedia.content.drafts import rerender_draft
from autonomedia.content.render import draft_limit
from autonomedia.core.config import PLATFORMS
from autonomedia.core.database import (
    async_approve_content,
    async_get_content_variants,
    async_get_contents,
    async_get_idea,
    async_list_contents,
    async_pause_content,
    async_resume_content,
    async_save_content,
)

router = APIRouter(prefix="/contents", tags=["contents"])


class ContentEdit(BaseModel):
    body: str


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    """Add the length budget and unresolved-brand warnings a rail row needs."""
    body = row.get("body") or ""
    try:
        limit: int | None = draft_limit(row["platform"])
    except ValueError:
        limit = None
    return {
        **row,
        "chars": len(body),
        "limit": limit,
        "warnings": unresolved_warnings(body),
    }


@router.get("")
async def list_contents(
    idea_id: str | None = None,
    latest_only: bool = False,
    q: str | None = None,
    platform: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return drafts for one idea, or a filtered view for the Contents page."""
    if idea_id:
        rows = await async_get_contents(idea_id)
    else:
        rows = await async_list_contents(
            latest_only=latest_only,
            q=q,
            platform=platform,
            status=status,
            limit=limit,
            offset=offset,
        )
    return [_decorate(row) for row in rows]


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
    row = await async_save_content(
        idea_id, platform, body, provider="operator", model="operator"
    )
    return _decorate(row)


@router.get("/{idea_id}/{platform}/variants")
async def list_variants(idea_id: str, platform: str) -> list[dict[str, Any]]:
    """Every stored spec for one idea and platform, newest first."""
    if platform not in PLATFORMS:
        raise HTTPException(status_code=404, detail=f"unknown platform: {platform}")
    return [
        _decorate(row)
        for row in await async_get_content_variants(idea_id, platform)
    ]


@router.post("/{idea_id}/{platform}/rerender", status_code=201)
async def rerender_content(idea_id: str, platform: str) -> dict[str, Any]:
    """Re-resolve handles, rewrite and render, then append a new spec row."""
    if platform not in PLATFORMS:
        raise HTTPException(status_code=404, detail=f"unknown platform: {platform}")
    idea = await async_get_idea(idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail=f"unknown idea: {idea_id}")
    return await rerender_draft(idea, platform)


@router.post("/{content_id}/approve")
async def approve_content(content_id: str) -> dict[str, Any]:
    """Approve exactly this draft row; later text does not inherit it."""
    row = await async_approve_content(content_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown content: {content_id}")
    return row


@router.post("/{content_id}/pause")
async def pause_content(content_id: str) -> dict[str, Any]:
    """Pause an approved draft without revoking its approval."""
    try:
        row = await async_pause_content(content_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown content: {content_id}")
    return row


@router.post("/{content_id}/resume")
async def resume_content(content_id: str) -> dict[str, Any]:
    """Resume a paused draft; returns 409 when it was never approved."""
    try:
        row = await async_resume_content(content_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown content: {content_id}")
    return row
