"""Compose-only scheduler loop.

Each pass picks ready ideas that have at least one verified platform, renders a
deterministic per-platform draft into ``contents`` (once; later passes reuse
it), types that draft into the platform's composer and records the attempt in
``post_history`` with the draft's ``content_id``. Nothing is submitted: there
is no publish code path.
"""

import asyncio
import json
import logging
from typing import Any

from autonomedia.browser.session import connection_status
from autonomedia.content.render import MODEL, PROVIDER, render_draft
from autonomedia.core.config import load_settings, settings
from autonomedia.core.database import async_get_ready_ideas as get_ready_ideas
from autonomedia.core.database import latest_content, record_post, save_content
from autonomedia.core.logging import configure_logging
from autonomedia.core.platform.base import ProfileMissing
from autonomedia.core.status import GREEN
from autonomedia.platforms.linkedin.task_handler import LinkedInHandler
from autonomedia.platforms.mastodon.task_handler import MastodonHandler
from autonomedia.platforms.x.task_handler import XHandler

logger = logging.getLogger("autonomedia.scheduler")


HandlerType = type[LinkedInHandler] | type[MastodonHandler] | type[XHandler]
HANDLERS: dict[str, HandlerType] = {
    "mastodon": MastodonHandler,
    "linkedin": LinkedInHandler,
    "x": XHandler,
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


def _target_platforms(idea: dict[str, Any]) -> list[str]:
    raw = idea["platforms"]
    return json.loads(raw) if isinstance(raw, str) else list(raw or [])


def _draft_for(idea: dict[str, Any], platform: str) -> dict[str, Any]:
    """Return the newest stored draft, rendering one on first use."""
    idea_id = idea["id"]
    draft = latest_content(idea_id, platform)
    if draft is not None:
        return draft
    body = render_draft(
        platform,
        idea.get("base_content") or "",
        profile_dir=str(settings.profile_dir(platform)),
    )
    return save_content(idea_id, platform, body, provider=PROVIDER, model=MODEL)


async def compose_platform(
    idea: dict[str, Any], platform: str, *, require_verified: bool = True
) -> bool:
    """Compose one platform; return True when the composer accepted the draft."""
    idea_id = idea["id"]
    if require_verified:
        verifications = json.loads(idea.get("verification_status") or "{}")
        if not verifications.get(platform, {}).get("verified", False):
            return False
    handler_class = HANDLERS.get(platform)
    if not handler_class:
        logger.error(f"No handler for platform {platform}")
        return False
    status = connection_status(settings.profile_dir(platform))
    if status != GREEN:
        logger.warning(
            f"Idea {idea_id} skipped {platform}: connection is {status}; "
            f"run `autonomedia connect {platform}`"
        )
        return False
    draft = _draft_for(idea, platform)
    handler = handler_class(str(settings.profile_dir(platform)), task_id=idea_id)
    try:
        await handler.compose(draft["body"], options={})
    except ProfileMissing as e:
        logger.warning(f"Idea {idea_id} skipped {platform}: {e}")
        return False
    except Exception as e:
        logger.exception(f"Failed to compose idea {idea_id} for {platform}: {e}")
        record_post(
            idea_id, platform, success=False, error=str(e), content_id=draft["id"]
        )
        return False
    record_post(idea_id, platform, success=True, content_id=draft["id"])
    logger.info(f"Composed idea {idea_id} for {platform} from {draft['spec_id']}")
    return True


async def process_idea(
    idea: dict[str, Any], platforms: list[str] | None = None
) -> None:
    """Compose one idea on each verified platform with a green connection."""
    composed = 0
    for platform in platforms or _target_platforms(idea):
        if await compose_platform(idea, platform, require_verified=platforms is None):
            composed += 1
        await asyncio.sleep(1)  # Small delay between platforms

    if composed:
        logger.info(
            f"Idea {idea['id']} composed on {composed} platform(s); nothing submitted"
        )


def main() -> None:
    """Run the compose loop until interrupted."""
    load_settings()
    configure_logging()
    asyncio.run(process_ready_ideas())


if __name__ == "__main__":
    main()
