# src/autonomedia/web/routers/schedule.py

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from autonomedia.browser.health import check_all
from autonomedia.core import events
from autonomedia.scheduler import (
    halt_scheduler,
    reset_halt,
    schedule_view,
    select_next,
    set_mode,
)

router = APIRouter()


class ModeRequest(BaseModel):
    mode: Literal["off", "dry", "live"]


class HaltRequest(BaseModel):
    reason: str | None = None


@router.get("/schedule")
async def get_schedule(
    probe: bool = Query(False, description="Probe live sessions before deciding"),
) -> dict[str, Any]:
    """Return the approved queue, next due instants and blocking reasons."""
    health = None
    if probe:
        results = await check_all()
        await asyncio.to_thread(events.record_probe_results, results)
        health = {item["platform"]: item.get("live") is True for item in results}
    view = await asyncio.to_thread(schedule_view, health=health)
    return {
        **view,
        "health_probed": probe,
        "selected": select_next(view),
    }


@router.post("/schedule/mode")
def set_scheduler_mode(payload: ModeRequest) -> dict[str, Any]:
    """Persist an operator mode; a running loop reads it on its next tick."""
    set_mode(payload.mode)
    view = schedule_view()
    return {**view, "selected": select_next(view)}


@router.post("/schedule/halt")
def halt_publishing(payload: HaltRequest | None = None) -> dict[str, Any]:
    """Halt scheduling and publishing until an operator clears the halt."""
    reason = halt_scheduler(payload.reason if payload else None)
    return {"halted": reason}


@router.post("/schedule/clear-halt")
def clear_halt_flag() -> dict[str, Any]:
    """Clear the persisted halt after the operator inspected the cause."""
    reset_halt()
    return {"halted": False}


@router.get("/schedule/next")
def get_next_scheduled() -> dict[str, Any] | None:
    """Return the next eligible content without probing or publishing."""
    return select_next(schedule_view())
