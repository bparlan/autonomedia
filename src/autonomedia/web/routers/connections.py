"""Connections router: the account plane shared by the rail and Platforms page.

One row per declared platform: the connectable ones first, then any name
declared in ``core.config.platforms`` without a session connector yet. Status is
never echoed from the stored ``connections.status`` column; it is derived from
the profile and its ``session.json`` on every read, so the rail and the
Platforms page always show the same live answer. Connect, refresh and remove
are the operator actions the Platforms page drives.
"""

import asyncio
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from autonomedia.browser.connect import ConnectTimeoutError, connect, revoke
from autonomedia.browser.health import check_all
from autonomedia.browser.session import connection_status, read_session
from autonomedia.core import events
from autonomedia.core.config import CONNECTABLE_PLATFORMS, PLATFORM_META, settings
from autonomedia.core.database import async_list_connections, upsert_connection
from autonomedia.core.status import PLANNED

router = APIRouter(prefix="/connections", tags=["connections"])


class ConnectRequest(BaseModel):
    handle: str


def _meta_fields(platform: str) -> dict[str, Any]:
    """The roster copy the rail and the platform cards render."""
    spec = PLATFORM_META[platform]
    return {
        "label": spec.label,
        "blurb": spec.blurb,
        "handle_placeholder": spec.handle_placeholder,
    }


def _row(platform: str, profile_path: str) -> dict[str, Any]:
    """Return the live view of one platform's account."""
    session = read_session(profile_path) or {}
    return {
        "platform": platform,
        **_meta_fields(platform),
        "connectable": True,
        "profile_path": profile_path,
        "status": connection_status(profile_path),
        "handle": session.get("handle"),
        "verified_at": session.get("verified_at"),
    }


def _planned_row(platform: str) -> dict[str, Any]:
    """A declared platform with no connector: shown, never operable."""
    return {
        "platform": platform,
        **_meta_fields(platform),
        "connectable": False,
        "profile_path": None,
        "status": PLANNED,
        "handle": None,
        "verified_at": None,
    }


def _require_platform(platform: str) -> None:
    if platform not in CONNECTABLE_PLATFORMS:
        raise HTTPException(status_code=404, detail=f"unknown platform: {platform}")


async def _roster() -> list[dict[str, Any]]:
    rows = await async_list_connections()
    paths = {row["platform"]: row["profile_path"] for row in rows}
    roster = [
        _row(platform, paths.get(platform) or str(settings.profile_dir(platform)))
        for platform in sorted(CONNECTABLE_PLATFORMS)
    ]
    roster.extend(
        _planned_row(platform)
        for platform, spec in PLATFORM_META.items()
        if not spec.connectable
    )
    return roster


@router.get("")
async def list_connections() -> list[dict[str, Any]]:
    """Return each supported platform with its live status and account."""
    return await _roster()


@router.get("/health")
async def connection_health() -> dict[str, Any]:
    """Probe the connected profiles against their platforms; read-only."""
    results = await check_all()
    await asyncio.to_thread(events.record_probe_results, results)
    return {"checked_at": datetime.now(UTC).isoformat(), "results": results}


@router.post("/{platform}/connect")
async def connect_platform(platform: str, request: ConnectRequest) -> dict[str, Any]:
    """Log in once through a headed browser and record the session."""
    _require_platform(platform)
    handle = request.handle.strip()
    if not handle:
        raise HTTPException(status_code=422, detail="a handle is required to connect")
    try:
        record = await connect(platform, handle=handle)
    except ConnectTimeoutError as exc:
        raise HTTPException(status_code=408, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _row(platform, record["profile_path"])


@router.post("/{platform}/refresh")
async def refresh_platform(platform: str) -> dict[str, Any]:
    """Re-derive one platform's status from its profile and persist it."""
    _require_platform(platform)
    rows = await async_list_connections()
    paths = {row["platform"]: row["profile_path"] for row in rows}
    profile_path = paths.get(platform) or str(settings.profile_dir(platform))
    row = _row(platform, profile_path)
    await asyncio.to_thread(
        upsert_connection, platform, profile_path, row["status"], row["verified_at"]
    )
    return row


@router.delete("/{platform}")
async def remove_platform(platform: str, confirm: bool = False) -> dict[str, Any]:
    """Wipe one platform's profile and session; ``confirm`` is mandatory."""
    _require_platform(platform)
    if not confirm:
        raise HTTPException(status_code=400, detail="removal requires confirm=true")
    rows = await async_list_connections()
    paths = {row["platform"]: row["profile_path"] for row in rows}
    profile_path = paths.get(platform) or str(settings.profile_dir(platform))
    record = await asyncio.to_thread(revoke, platform, profile_path)  # rmtree
    return _row(platform, record["profile_path"])
