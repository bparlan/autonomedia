"""Posting router for triggering manual or automated one-shot posting via API."""

import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from src.autonomedia.ai.rewrites import rewrite_for_platform
from src.autonomedia.core.database import async_get_idea
from src.autonomedia.core.status import FAILED, PENDING_REWRITE

logger = logging.getLogger("api_posting")

router = APIRouter(prefix="/post", tags=["posting"])


class PostRequest(BaseModel):
    platforms: list[str] | None = None


@router.post("/{idea_id}")
async def trigger_post(
    idea_id: str, payload: PostRequest | None = None
) -> dict[str, Any]:
    """Trigger posting of a specific idea to specified or all target platforms."""
    idea = await async_get_idea(idea_id)
    if not idea:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Idea {idea_id} not found",
        )

    base_content = idea["base_content"]
    reference_link = idea.get("link_url")

    # Determine target platforms
    target_platforms = payload.platforms if payload and payload.platforms else []
    if not target_platforms:
        raw_platforms = idea.get("platforms", "[]")
        if isinstance(raw_platforms, str):
            try:
                target_platforms = json.loads(raw_platforms)
            except Exception:
                target_platforms = []
        elif isinstance(raw_platforms, list):
            target_platforms = raw_platforms

    if not target_platforms:
        target_platforms = ["linkedin", "mastodon", "x"]

    results = {}
    for platform in target_platforms:
        platform = platform.lower()
        logger.info(f"API generating rewrite for idea {idea_id} to {platform}")
        try:
            # 1. Generate rewrite for platform (preview only — no post executed)
            rewritten = rewrite_for_platform(
                base_content, platform, reference_link
            )
            results[platform] = {"status": PENDING_REWRITE, "rewrite": rewritten}

        except Exception as e:
            err_msg = str(e)
            logger.exception(f"Error rewriting idea {idea_id} for {platform}: {e}")
            results[platform] = {"status": FAILED, "error": err_msg}

    return {
        "idea_id": idea_id,
        "dry_run": True,
        "results": results,
    }
