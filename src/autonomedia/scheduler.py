"""Compose-only scheduler loop.

Each pass picks approved ideas that have at least one verified platform and
types the draft into that platform's composer. Nothing is submitted: there is
no publish code path. Idea status and ``post_history`` are deliberately left
untouched, because composing publishes nothing.
"""

import asyncio
import json
import logging
from typing import Any

from autonomedia.core.config import load_settings, settings
from autonomedia.core.database import async_get_ready_ideas as get_ready_ideas
from autonomedia.core.database import get_pool
from autonomedia.core.logging import configure_logging
from autonomedia.core.platform.base import ProfileMissing
from autonomedia.platforms.linkedin.task_handler import (
    LinkedInHandler as LinkedInHandlerOriginal,
)
from autonomedia.platforms.mastodon.task_handler import (
    MastodonHandler as MastodonHandlerOriginal,
)
from autonomedia.platforms.x.task_handler import XHandler as XHandlerOriginal

logger = logging.getLogger("autonomedia.scheduler")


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
    """Compose every ready idea, then wait a minute before looking again."""
    while True:
        try:
            ideas = await get_ready_ideas()
            logger.info(f"Found {len(ideas)} ready ideas")
            for idea in ideas:
                try:
                    await process_idea(idea)
                except Exception:
                    logger.exception(f"Error composing idea {idea['id']}")
            await asyncio.sleep(60)
        except Exception as e:
            logger.exception(f"Error in scheduler loop: {e}")
            await asyncio.sleep(60)


def _is_platform_paused(platform: str) -> bool:
    """Return True when the platform is recorded as paused."""
    row = (
        get_pool()
        .execute("SELECT is_paused FROM platforms WHERE name = ?", (platform,))
        .fetchone()
    )
    return bool(row and row["is_paused"])


async def process_idea(idea: dict[str, Any]) -> None:
    """Compose one idea on each verified, unpaused platform."""
    idea_id = idea["id"]
    platforms = (
        json.loads(idea["platforms"])
        if isinstance(idea["platforms"], str)
        else idea["platforms"]
    )
    verifications = json.loads(idea.get("verification_status") or "{}")
    # MVP: compose the base content as-is; rewrites are deferred.
    text = idea["base_content"] or ""
    composed = 0

    for platform in platforms:
        if not verifications.get(platform, {}).get("verified", False):
            continue
        if _is_platform_paused(platform):
            logger.info(f"Idea {idea_id} skipped: platform {platform} is paused")
            continue
        handler_class = HANDLERS.get(platform)
        if not handler_class:
            logger.error(f"No handler for platform {platform}")
            continue
        handler = handler_class(
            str(settings.profile_dir(platform)), task_id=idea_id
        )
        try:
            await handler.compose(text, options={})
            composed += 1
            logger.info(f"Composed idea {idea_id} for {platform}")
        except ProfileMissing as e:
            logger.warning(f"Idea {idea_id} skipped {platform}: {e}")
        except Exception as e:
            logger.exception(
                f"Failed to compose idea {idea_id} for {platform}: {e}"
            )
        await asyncio.sleep(1)  # Small delay between platforms

    if composed:
        logger.info(
            f"Idea {idea_id} composed on {composed} platform(s); "
            "no post_history row written and status left unchanged"
        )


def main() -> None:
    """Run the compose loop until interrupted."""
    load_settings()
    configure_logging()
    asyncio.run(process_ready_ideas())


if __name__ == "__main__":
    main()
