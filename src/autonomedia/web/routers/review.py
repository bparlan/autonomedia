"""The review queue (P4.3): list drafts with checks, reject, approve passing."""

from typing import Any

from fastapi import APIRouter, HTTPException

from autonomedia.core.database import ContentNotRejectable, get_idea, reject_content
from autonomedia.lifecycle import with_states
from autonomedia.review import approve_passing, queue

router = APIRouter()


@router.get("/review")
def get_review(idea_id: str | None = None) -> dict[str, Any]:
    """Drafts awaiting review with their checks; plain ``def``, off the loop."""
    items = queue(idea_id)
    return {"count": len(items), "items": items}


@router.post("/contents/{content_id}/reject")
def reject(content_id: str) -> dict[str, Any]:
    """Reject one draft: kept, never posted, and replaced by the reserve."""
    try:
        row = reject_content(content_id)
    except ContentNotRejectable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown content: {content_id}")
    return with_states([row])[0]


@router.post("/ideas/{idea_id}/approve-passing")
def approve_all_passing(idea_id: str) -> dict[str, Any]:
    """Approve every queued draft of the idea whose checks all pass."""
    if get_idea(idea_id) is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    return approve_passing(idea_id)
