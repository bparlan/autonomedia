"""The Timeline (P5.4): past events and the 7-day forecast."""

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from autonomedia.forecast import DEFAULT_DAYS, MAX_DAYS
from autonomedia.timeline import future, past

router = APIRouter()


@router.get("/forecast")
async def get_forecast(
    days: int = Query(DEFAULT_DAYS, ge=1, le=MAX_DAYS),
    fresh: bool = False,
) -> dict[str, Any]:
    """What the scheduler would post over the next ``days`` (nothing is posted)."""
    try:
        return await future(days, fresh=fresh)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/timeline")
async def get_timeline(
    days: int = Query(DEFAULT_DAYS, ge=1, le=MAX_DAYS),
    fresh: bool = False,
) -> dict[str, Any]:
    """The last ``days`` of events, and the forecast for the next ``days``."""
    import asyncio

    try:
        ahead = await future(days, fresh=fresh)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {
        "days": days,
        "past": await asyncio.to_thread(past, days),
        "forecast": ahead,
    }
