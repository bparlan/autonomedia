"""Operator flows that establish or drop a platform session.

``connect`` opens the platform's persistent profile headed and waits until the
platform itself hands out a session cookie, so the operator's own login is the
only way in: the runtime never types into credential fields or clicks a
sign-in control. On detection it records the deterministic fingerprint in
``session.json`` and marks the connection ``green``. ``revoke`` wipes the
profile and the session file and returns the platform to ``uninitialized``.
"""

import asyncio
import shutil
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from autonomedia.browser.provider import BrowserProvider
from autonomedia.browser.session import (
    UNINITIALIZED,
    connection_status,
    delete_session,
    write_session,
)
from autonomedia.core.config import settings
from autonomedia.core.database import upsert_connection

ProviderFactory = Callable[..., Any]

# Cookies each platform only sets once the operator really is signed in.
SESSION_COOKIES: dict[str, tuple[str, ...]] = {
    "mastodon": ("_mastodon_session", "mastodon_session"),
    "linkedin": ("li_at",),
    "x": ("auth_token",),
}


class ConnectTimeoutError(RuntimeError):
    """Raised when the operator never completes the login within the window."""


async def session_present(context: Any, platform: str) -> bool:
    """Return True once the platform holds a live session cookie."""
    cookies = await context.cookies()
    expected = SESSION_COOKIES.get(platform)
    if expected is None:
        return any(cookie.get("value") for cookie in cookies)
    return any(
        cookie.get("name") in expected and cookie.get("value") for cookie in cookies
    )


async def connect(
    platform: str,
    *,
    handle: str | None = None,
    provider_factory: ProviderFactory | None = None,
    prompt: Callable[[str], str] | None = None,
    wait_seconds: float = 300.0,
    poll_seconds: float = 2.0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Log in once, persist the session and return the connection record."""
    profile_dir = settings.profile_dir(platform)
    profile_dir.mkdir(parents=True, exist_ok=True)
    factory = provider_factory or BrowserProvider
    ask = prompt or input
    if not handle:
        handle = await asyncio.to_thread(ask, f"Your {platform} handle: ")
    handle = (handle or "").strip()
    if not handle:
        raise ValueError("a handle is required to connect a platform")

    deadline = time.monotonic() + wait_seconds
    async with factory(str(profile_dir), task_id=f"connect-{platform}") as context:
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(settings.platform_url(platform))
        while not await session_present(context, platform):
            if time.monotonic() >= deadline:
                raise ConnectTimeoutError(
                    f"{platform}: login not detected within {wait_seconds:.0f}s"
                )
            await asyncio.sleep(poll_seconds)

    session = write_session(profile_dir, handle, now=now)
    status = connection_status(profile_dir, now=now)
    upsert_connection(
        platform,
        str(profile_dir),
        status=status,
        last_check=session["verified_at"],
    )
    return {
        "platform": platform,
        "handle": handle,
        "profile_path": str(profile_dir),
        "status": status,
        "verified_at": session["verified_at"],
    }


def revoke(platform: str) -> dict[str, Any]:
    """Delete the session and wipe the local profile for one platform."""
    profile_dir = Path(settings.profile_dir(platform))
    delete_session(profile_dir)
    if profile_dir.is_dir():
        shutil.rmtree(profile_dir)
    upsert_connection(platform, str(profile_dir), status=UNINITIALIZED)
    return {
        "platform": platform,
        "status": UNINITIALIZED,
        "profile_path": str(profile_dir),
    }


__all__ = [
    "SESSION_COOKIES",
    "ConnectTimeoutError",
    "connect",
    "revoke",
    "session_present",
]
