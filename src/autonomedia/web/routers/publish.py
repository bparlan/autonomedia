"""Publish router: the one endpoint that clicks Publish."""

import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from pydantic import BaseModel

from autonomedia.core.database import async_init_db
from autonomedia.publish import PublishError, check_publish_ready, run_publish

logger = logging.getLogger("api_publish")

router = APIRouter(prefix="/ideas", tags=["publish"])


class PublishRequest(BaseModel):
    platform: str


@router.post("/{idea_id}/publish", status_code=status.HTTP_202_ACCEPTED)
async def publish_idea(
    idea_id: str, payload: PublishRequest, background: BackgroundTasks
) -> dict[str, Any]:
    """Validate the gates and schedule one publish attempt for one platform."""
    await async_init_db()
    try:
        check_publish_ready(idea_id, payload.platform)
    except PublishError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    background.add_task(run_publish, idea_id, payload.platform, "manual")
    logger.info(f"Publish scheduled for {idea_id} on {payload.platform}")
    return {
        "idea_id": idea_id,
        "platform": payload.platform,
        "status": "publishing",
        "attempt": "scheduled",
    }
