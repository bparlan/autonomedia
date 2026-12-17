"""The one background worker that drains the ``jobs`` table (plan §4).

Each job kind registers a planner (queues work), a gate (may it run now:
switches and rate limits) and a handler. One cycle plans every kind, then runs
due jobs one at a time, per kind, until a gate closes or ``PER_CYCLE`` jobs
ran. The model never runs on a request path: the UI only reads the results.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from autonomedia import reserve
from autonomedia.core import jobs

logger = logging.getLogger("autonomedia.worker")

PER_CYCLE = 3


@dataclass(frozen=True)
class JobKind:
    plan: Callable[[], dict[str, Any]]
    ready: Callable[[], bool]
    handle: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


KINDS: dict[str, JobKind] = {
    reserve.JOB_KIND: JobKind(reserve.plan, reserve.ready, reserve.handle),
}


async def run_cycle() -> int:
    """Plan every kind, then run due jobs; return how many ran."""
    ran = 0
    for name, kind in KINDS.items():
        try:
            await asyncio.to_thread(kind.plan)
        except Exception:  # noqa: BLE001 - a planner bug must not stop the worker
            logger.exception("job planning failed", extra={"job": name})
        while ran < PER_CYCLE and await asyncio.to_thread(kind.ready):
            job = await asyncio.to_thread(jobs.claim_next, name)
            if job is None:
                break
            ran += 1
            try:
                result = await kind.handle(job)
            except Exception as exc:  # noqa: BLE001 - recorded and retried
                status = await asyncio.to_thread(
                    jobs.fail, job["id"], f"{type(exc).__name__}: {exc}"
                )
                logger.warning(
                    "job failed", extra={"job": name, "key": job["key"], "now": status}
                )
                continue
            await asyncio.to_thread(jobs.finish, job["id"])
            logger.info("job done", extra={"job": name, "key": job["key"], **result})
    return ran


async def run_worker(stop: asyncio.Event, *, interval: float = 60) -> None:
    """Recover interrupted jobs, then run a cycle every ``interval`` seconds."""
    recovered = await asyncio.to_thread(jobs.recover)
    if recovered:
        logger.info("jobs recovered", extra={"count": recovered})
    while not stop.is_set():
        try:
            await run_cycle()
        except Exception:  # noqa: BLE001 - never end the worker loop
            logger.exception("job cycle failed")
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=interval)


__all__ = ["KINDS", "PER_CYCLE", "JobKind", "run_cycle", "run_worker"]
