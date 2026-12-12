"""Connections router: the session-plane roster shown in the rail."""

from typing import Any

from fastapi import APIRouter

from autonomedia.browser.session import connection_status
from autonomedia.core.database import async_list_connections

router = APIRouter(prefix="/connections", tags=["connections"])


@router.get("")
async def list_connections() -> list[dict[str, Any]]:
    """Return each platform with its live status derived from the profile."""
    rows = await async_list_connections()
    return [
        {**row, "status": connection_status(row["profile_path"])} for row in rows
    ]
