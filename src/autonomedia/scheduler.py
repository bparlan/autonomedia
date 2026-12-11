"""Simple scheduler for cooldown-aware posting."""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from autonomedia.core.config import load_settings, settings
from autonomedia.core.database import (
    BACKOFF_BASE_SECONDS,
    MAX_ATTEMPTS,
    get_pool,
)
from autonomedia.core.database import (
    async_get_ready_ideas as get_ready_ideas,
)
from autonomedia.core.database import (
    async_record_post as record_post,
)
from autonomedia.core.logging import configure_logging
from autonomedia.core.status import POSTED, PUBLISHED
from autonomedia.platforms.linkedin.task_handler import (
    LinkedInHandler as LinkedInHandlerOriginal,
)
from autonomedia.platforms.mastodon.task_handler import (
    MastodonHandler as MastodonHandlerOriginal,
)
from autonomedia.platforms.x.task_handler import XHandler as XHandlerOriginal

logger = logging.getLogger("autonomedia.scheduler")


# Handler registry
HandlerType = (
    type[LinkedInHandlerOriginal]
    | type[MastodonHandlerOriginal]
    | type[XHandlerOriginal]
)
HANDLERS: dict[str, HandlerType] = {
    "mastodon": MastodonHandlerOriginal,
    "linkedin": LinkedInHandlerOriginal,
    "x": XHandlerOriginal,
}


async def process_ready_ideas() -> None:
    """Main processing loop for ready-to-post ideas."""
    while True:
        try:
            ideas = await get_ready_ideas()
            logger.info(f"Found {len(ideas)} ready ideas")
            for idea in ideas:
                try:
                    if _is_in_backoff(idea):
                        logger.info(
                            f"Idea {idea['id']} waiting for retry backoff "
                            f"(attempt {idea['attempt_count']})"
                        )
                        continue
                    await process_idea(idea)
                except Exception:
                    logger.exception(f"Error processing idea {idea['id']}")
            await asyncio.sleep(60)  # Check every minute
        except Exception as e:
            logger.exception(f"Error in scheduler loop: {e}")
            await asyncio.sleep(60)


def _is_in_backoff(idea: dict[str, Any]) -> bool:
    """Return True while a failed idea waits for its next exponential retry."""
    attempts = int(idea.get("attempt_count") or 0)
    raw = idea.get("last_attempt_at")
    if attempts <= 0 or not raw:
        return False
    last_attempt = datetime.fromisoformat(raw)
    if last_attempt.tzinfo is None:
        last_attempt = last_attempt.replace(tzinfo=UTC)
    delay = BACKOFF_BASE_SECONDS * 2 ** (attempts - 1)
    return datetime.now(UTC) - last_attempt < timedelta(seconds=delay)


def _is_platform_paused(platform: str) -> bool:
    """Return True when the platform is recorded as paused."""
    row = (
        get_pool()
        .execute("SELECT is_paused FROM platforms WHERE name = ?", (platform,))
        .fetchone()
    )
    return bool(row and row["is_paused"])


def _get_last_posted_at(idea_id: str, platform: str) -> datetime | None:
    """Return the last successful posting time for idea/platform, if any."""
    row = (
        get_pool()
        .execute(
            "SELECT MAX(COALESCE(last_posted_at, created_at)) AS last_posted_at "
            "FROM post_history "
            "WHERE idea_id = ? AND platform = ? AND status IN (?, ?)",
            (idea_id, platform, POSTED, PUBLISHED),
        )
        .fetchone()
    )
    value = row["last_posted_at"] if row else None
    if not value:
        return None
    posted_at = datetime.fromisoformat(value)
    return posted_at if posted_at.tzinfo else posted_at.replace(tzinfo=UTC)


async def process_idea(idea: dict[str, Any]) -> None:
    """Process a single idea for all platforms."""
    idea_id = idea["id"]
    platforms = (
        json.loads(idea["platforms"])
        if isinstance(idea["platforms"], str)
        else idea["platforms"]
    )
    verifications = json.loads(idea.get("verification_status", "{}"))
    cooldown_hours = float(idea.get("cooldown_hours", 168))
    base_content = idea["base_content"]

    for platform in platforms:
        if not verifications.get(platform, {}).get("verified", False):
            continue
        if _is_platform_paused(platform):
            logger.info(f"Idea {idea_id} skipped: platform {platform} is paused")
            continue
        last_posted_at = _get_last_posted_at(idea_id, platform)
        if last_posted_at and (
            datetime.now(UTC) - last_posted_at < timedelta(hours=cooldown_hours)
        ):
            logger.info(f"Idea {idea_id} on platform {platform} still in cooldown")
            continue
        # MVP: post the base content as-is; rewrites are deferred.
        text = base_content
        # Post via handler
        handler_class = HANDLERS.get(platform)
        if not handler_class:
            logger.error(f"No handler for platform {platform}")
            continue
        handler = handler_class(
            str(settings.profile_dir(platform)),
            task_id=idea_id,
            auth_token=settings.auth_token(platform),
        )
        try:
            result = await handler.post(text, options={})
            url = result.get("url") if isinstance(result, dict) else None
            await record_post(idea_id, platform, True, url=url)
            logger.info(f"Posted idea {idea_id} to {platform}: {url or 'no url'}")
        except Exception as e:
            logger.exception(f"Failed to post idea {idea_id} to {platform}: {e}")
            attempts = await record_post(idea_id, platform, False, error=str(e))
            if attempts >= MAX_ATTEMPTS:
                logger.error(
                    f"Idea {idea_id} reached {MAX_ATTEMPTS} attempts; marked failed"
                )
                return
        await asyncio.sleep(1)  # Small delay between platforms


def main() -> None:
    """Run the posting loop until interrupted."""
    load_settings()
    configure_logging()
    asyncio.run(process_ready_ideas())


if __name__ == "__main__":
    main()
