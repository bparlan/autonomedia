"""``GET /api/reserve``: the rewrite reserve (P4.1) and its queued jobs."""

from typing import Any

from fastapi import APIRouter

from autonomedia.reserve import status

router = APIRouter()


@router.get("/reserve")
def get_reserve() -> dict[str, Any]:
    """Read-only; a plain ``def`` so FastAPI runs it off the event loop."""
    return status()
