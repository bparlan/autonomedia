import asyncio
import json
import logging
import signal
import sys
from datetime import UTC, datetime
from pathlib import Path

from src.autonomedia.core.database import get_pool
from src.autonomedia.core.error_resolver import ErrorResolver
from src.autonomedia.core.logger import log_post_event
from src.autonomedia.core.status import FAILED, HALTED, POSTED

error_resolver = ErrorResolver()


# Add project root to sys.path
sys.path.append(str(Path(__file__).resolve().parents[2]))

# Setup structured logging
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("worker")

MAX_RETRIES = 3


# Platform Registry - using async handlers from platform modules
PLATFORM_HANDLERS = {}


def is_platform_halted(platform):
    pool = get_pool()
    row = pool.execute(
        "SELECT status FROM platform_health WHERE platform_name = ?", (platform,)
    ).fetchone()
    status = row["status"] if row else None
    return status == HALTED


async def execute_task(task):
    """Executes the task logic with platform routing via registry."""
    task_dict = dict(task) if not isinstance(task, dict) else task

    content = task_dict.get("prepared_content")
    platform = task_dict.get("platform", "mastodon")
    task_id = task_dict.get("id")

    # Halt check
    pool = get_pool()
    row = pool.execute(
        "SELECT is_paused FROM platforms WHERE name = ?", (platform,)
    ).fetchone()
    if row and row["is_paused"]:
        logger.info(f"Skipping {task_id}: Platform {platform} is PAUSED.")
        return

    # Legacy Halt check
    if is_platform_halted(platform):
        logger.info(f"Skipping {task_id}: Platform {platform} is HALTED.")
        return

    handler = PLATFORM_HANDLERS.get(platform)
    if not handler:
        raise ValueError(f"Unknown platform: {platform}")

    return await handler(content, task_id)


async def worker(name, queue, stop_event):
    """
    Generic worker that consumes tasks from the queue with retry logic.
    """
    while not stop_event.is_set():
        try:
            task = await asyncio.wait_for(queue.get(), timeout=1.0)
        except TimeoutError:
            continue
        except asyncio.CancelledError:
            break

        task_id = task.get("id")
        platform = task.get("platform", "mastodon")

        logger.info(
            json.dumps(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "level": "info",
                    "message": f"Worker {name} started task",
                    "task_id": task_id,
                }
            )
        )

        start_time = datetime.now()

        for attempt in range(MAX_RETRIES):
            try:
                await execute_task(task)
                duration = (datetime.now() - start_time).total_seconds()
                log_post_event(task_id, platform, POSTED, duration=duration)

                # Mark as 'posted' in DB
                pool = get_pool()
                pool.execute(
                    f"UPDATE ideas SET status = {POSTED!r} WHERE id = ?", (task_id,)
                )
                pool.commit()

                logger.info(
                    json.dumps(
                        {
                            "timestamp": datetime.now(UTC).isoformat(),
                            "level": "info",
                            "message": "Task success",
                            "task_id": task_id,
                        }
                    )
                )
                break
            except Exception as e:
                # Artifact capture
                import os

                try:
                    os.makedirs("storage/screenshots", exist_ok=True)

                    def _write_artifact():
                        with open(f"storage/screenshots/{task_id}.png", "wb") as f:
                            f.write(b"placeholder")
                        with open(f"storage/dom/{task_id}.html", "w") as f:
                            f.write("<html></html>")

                    await asyncio.to_thread(_write_artifact)
                except Exception as artifact_err:
                    logger.error(f"Artifact capture failed: {artifact_err}")

                last_error = str(e)
                error_type = error_resolver.classify(e)

                logger.warning(
                    json.dumps(
                        {
                            "timestamp": datetime.now(UTC).isoformat(),
                            "level": "warning",
                            "message": f"Task attempt {attempt + 1} failed",
                            "error": last_error,
                            "task_id": task_id,
                            "type": error_type,
                        }
                    )
                )

                if error_type == "fatal":
                    logger.info(
                        f"Fatal error detected for {task_id}, skipping retries."
                    )
                    break

                if attempt < MAX_RETRIES - 1:
                    await asyncio.sleep(2**attempt)  # Exponential backoff
                else:
                    log_post_event(
                        task_id,
                        platform,
                        "failed",
                        error_log=str(e),
                    )

                    # Mark as 'failed' in DB
                    pool = get_pool()
                    pool.execute(
                        f"UPDATE ideas SET status = {FAILED!r}, error_log = ? "
                        "WHERE id = ?",
                        (last_error, task_id),
                    )
                    pool.execute(
                        "UPDATE platform_health SET failure_count = failure_count + 1 "
                        "WHERE platform_name = ?",
                        (platform,),
                    )
                    pool.commit()
                    res = pool.execute(
                        "SELECT failure_count FROM platform_health "
                        "WHERE platform_name = ?",
                        (platform,),
                    ).fetchone()
                    if res and res["failure_count"] >= 3:
                        pool.execute(
                            f"UPDATE platform_health SET status = {HALTED!r} "
                            "WHERE platform_name = ?"
                        )
                        pool.commit()
                        logger.error(f"Circuit breaker triggered for {platform}")

                    logger.error(
                        json.dumps(
                            {
                                "timestamp": datetime.now(UTC).isoformat(),
                                "level": "error",
                                "message": "Task failed after max retries",
                                "task_id": task_id,
                            }
                        )
                    )

        queue.task_done()
        logger.info(
            json.dumps(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "level": "info",
                    "message": f"Worker {name} finished task",
                    "task_id": task_id,
                }
            )
        )


async def poller(queue, stop_event):
    """Polls database for ready tasks."""
    logger.info("Poller started")
    while not stop_event.is_set():
        try:
            pool = get_pool()
            row = pool.execute("""
                UPDATE ideas
                SET status = 'posting',
                    attempt_count = attempt_count + 1,
                    last_attempt_at = CURRENT_TIMESTAMP
                WHERE id = (
                    SELECT id FROM ideas
                    WHERE status = {READY_TO_POST!r}
                    ORDER BY created_at ASC
                    LIMIT 1
                )
                RETURNING *
            """).fetchone()

            if row:
                logger.info(f"Poller found task: {row['id']}")
                queue.put_nowait(dict(row))

        except Exception as e:
            logger.error(f"Poller error: {e}")

        await asyncio.sleep(10)


async def main():
    queue = asyncio.Queue()
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    poller_task = asyncio.create_task(poller(queue, stop_event))
    workers = [
        asyncio.create_task(worker(f"w-{i}", queue, stop_event)) for i in range(2)
    ]

    try:
        await stop_event.wait()
    finally:
        stop_event.set()
        await asyncio.gather(poller_task, *workers, return_exceptions=True)
        logger.info("Worker system successfully shut down")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
