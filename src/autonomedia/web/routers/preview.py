"""Preview router: deterministic per-platform rewrites, no publishing."""

import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from autonomedia.ai.rewrites import rewrite_for_platform
from autonomedia.core.database import async_get_idea
from autonomedia.core.status import FAILED

logger = logging.getLogger("api_preview")

router = APIRouter(prefix="/ideas", tags=["preview"])


class PreviewRequest(BaseModel):
    platforms: list[str] | None = None


@router.post("/{idea_id}/preview")
async def preview_rewrites(
    idea_id: str, payload: PreviewRequest | None = None
) -> dict[str, Any]:
    """Return per-platform rewrite previews for one idea; never publishes."""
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
        logger.info("API generating rewrite for idea %s to %s", idea_id, platform)
        try:
            # 1. Generate rewrite for platform (preview only — no post executed)
            rewritten = rewrite_for_platform(base_content, platform, reference_link)
            results[platform] = {"rewrite": rewritten}

        except Exception as e:
            err_msg = str(e)
            logger.exception("Error rewriting idea %s for %s: %s", idea_id, platform, e)
            results[platform] = {"status": FAILED, "error": err_msg}

    return {
        "idea_id": idea_id,
        "dry_run": True,
        "results": results,
    }
