"""``GET /api/rail``: everything the left panel shows, in one request."""

from typing import Any

from fastapi import APIRouter

from autonomedia.rail import rail_payload

router = APIRouter()


@router.get("/rail")
def get_rail() -> dict[str, Any]:
    """Local state only (database, session files, heartbeat); never probes.

    A plain ``def``: FastAPI runs it in its thread pool, off the event loop.
    """
    return rail_payload()
