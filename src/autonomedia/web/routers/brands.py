"""Brands router: one handle per platform, rendered into every draft."""

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from autonomedia.content import brand_usage
from autonomedia.core.config import CONNECTABLE_PLATFORMS
from autonomedia.core.database import (
    async_archive_brand,
    async_brand_coverage,
    async_create_brand,
    async_list_brands,
    async_set_brand_handle,
    async_touch_brand,
    async_update_brand,
)

router = APIRouter(prefix="/brands", tags=["brands"])


class BrandCreate(BaseModel):
    key: str = Field(min_length=1)
    display_name: str | None = None
    hashtag: str | None = None


class BrandUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1)
    hashtag: str | None = None


class HandleWrite(BaseModel):
    username: str = Field(min_length=1)
    profile_url: str | None = None


@router.get("")
async def list_brands(include_archived: bool = False) -> list[dict[str, Any]]:
    """Active brands by default; archived rows are opt-in for restore."""
    return await async_list_brands(include_archived)


@router.get("/tokens")
async def brand_tokens() -> list[str]:
    """Tokens an operator can paste into an idea body."""
    return ["{{brand:" + brand["key"] + "}}" for brand in await async_list_brands()]


@router.get("/coverage")
async def coverage() -> list[dict[str, Any]]:
    """Active brands and the connectable platforms they have no handle on."""
    return await async_brand_coverage()


@router.get("/usage")
async def usage() -> dict[str, Any]:
    """Which ideas use each brand (token or typed), and the handles they need."""
    return await asyncio.to_thread(brand_usage.usage)


@router.post("", status_code=201)
async def create_brand(payload: BrandCreate) -> dict[str, Any]:
    key = payload.key.strip()
    if not key:
        raise HTTPException(status_code=422, detail="key must not be empty")
    row = await async_create_brand(key, payload.display_name, payload.hashtag)
    if row is None:
        raise HTTPException(status_code=409, detail=f"brand already exists: {key}")
    return row


@router.patch("/{key}")
async def update_brand(key: str, payload: BrandUpdate) -> dict[str, Any]:
    if payload.display_name is None and payload.hashtag is None:
        raise HTTPException(
            status_code=422, detail="display_name or hashtag is required"
        )
    row = await async_update_brand(key, payload.display_name, payload.hashtag)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown brand: {key}")
    return row


@router.put("/{key}/handles/{platform}")
async def put_handle(key: str, platform: str, payload: HandleWrite) -> dict[str, Any]:
    if platform not in CONNECTABLE_PLATFORMS:
        raise HTTPException(
            status_code=422, detail=f"platform is not connectable: {platform}"
        )
    username = payload.username.strip()
    if not username:
        raise HTTPException(status_code=422, detail="username must not be empty")
    row = await async_set_brand_handle(key, platform, username, payload.profile_url)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown brand: {key}")
    return row


@router.post("/{key}/recheck")
async def recheck_brand(key: str) -> dict[str, Any]:
    """Mark the handles as checked now; a manual claim, never a scrape."""
    row = await async_touch_brand(key)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown brand: {key}")
    return row


@router.post("/{key}/archive")
async def archive_brand(key: str) -> dict[str, Any]:
    row = await async_archive_brand(key, True)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown brand: {key}")
    return row


@router.post("/{key}/unarchive")
async def unarchive_brand(key: str) -> dict[str, Any]:
    row = await async_archive_brand(key, False)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown brand: {key}")
    return row
