"""The timeline (plan P5.4): what happened, now, and what would happen next.

The past side reads the event log: posts and their outcomes, halts, wakes and
review decisions. The future side is the forecast (``forecast.py``): the real
selector on a simulated clock over a copy of the database. Both are plain
reads; the forecast is cached briefly because it copies the database.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from autonomedia.core import events
from autonomedia.forecast import DEFAULT_DAYS, forecast

PAST_KINDS = (
    "publish.published",
    "publish.failed",
    "publish.needs_review",
    "publish.needs_auth",
    "publish.interrupted",
    "publish.link_recorded",
    "scheduler.halted",
    "scheduler.resumed",
    "scheduler.woke",
    "content.rejected",
    "rewrite.generated",
    "idea.archived",
    "idea.edited",
)
PAST_LIMIT = 300
CACHE_SECONDS = 120.0

_cache: dict[int, tuple[float, dict[str, Any]]] = {}


def past(days: int, now: datetime | None = None) -> list[dict[str, Any]]:
    """Timeline events of the last ``days``, newest first, with a summary."""
    current = now or datetime.now(UTC)
    found = events.recent(
        PAST_LIMIT, kinds=PAST_KINDS, since=current - timedelta(days=days)
    )
    return [
        {**event, "summary": events.KINDS[event["kind"]].summary} for event in found
    ]


async def future(days: int = DEFAULT_DAYS, *, fresh: bool = False) -> dict[str, Any]:
    """The forecast, reused for ``CACHE_SECONDS`` unless ``fresh``."""
    cached = _cache.get(days)
    if cached and not fresh and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    result = await forecast(days)
    _cache[days] = (time.monotonic(), result)
    return result


__all__ = ["PAST_KINDS", "future", "past"]
