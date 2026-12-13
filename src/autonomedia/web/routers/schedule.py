# src/autonomedia/web/routers/schedule.py

from typing import Any

from fastapi import APIRouter, Query

from autonomedia.browser.health import check_all
from autonomedia.scheduler import reset_halt, schedule_view, select_next

router = APIRouter()


@router.get("/schedule")
async def get_schedule(
    probe: bool = Query(False, description="Probe live sessions before deciding"),
) -> dict[str, Any]:
    """Return the approved queue, next due instants and blocking reasons."""
    health = None
    if probe:
        results = await check_all()
        health = {item["platform"]: item.get("live") is True for item in results}
    view = schedule_view(health=health)
    return {
        **view,
        "health_probed": probe,
        "selected": select_next(view),
    }


@router.post("/schedule/clear-halt")
async def clear_halt_flag() -> dict[str, Any]:
    """Clear the persisted halt after the operator inspected the cause."""
    reset_halt()
    return {"halted": False}


@router.get("/schedule/next")
async def get_next_scheduled() -> dict[str, Any] | None:
    """Return the next eligible content without probing or publishing."""
    return select_next(schedule_view())
