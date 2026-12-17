"""``GET /api/reserve``: the rewrite reserve (P4.1) and its queued jobs."""

from typing import Any

from fastapi import APIRouter, HTTPException

from autonomedia.reserve import draft_checks, status

router = APIRouter()


@router.get("/reserve")
def get_reserve() -> dict[str, Any]:
    """Read-only; a plain ``def`` so FastAPI runs it off the event loop."""
    return status()


@router.get("/contents/{content_id}/checks")
def get_checks(content_id: str) -> dict[str, Any]:
    """The mechanical checks (P4.2) for one stored draft: link, brands,
    limit and freshness against the pair's other variants."""
    result = draft_checks(content_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"unknown content: {content_id}")
    return result
