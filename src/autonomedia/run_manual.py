"""Manual one-shot posting for a topic."""

import argparse
import asyncio
import logging
import os

from src.autonomedia.ai.rewrites import rewrite_for_platform
from src.autonomedia.core.database import (
    async_get_idea,
    async_init_db,
    async_mark_posted,
    async_record_post,
    async_update_idea_status,
)
from src.autonomedia.platforms.linkedin.task_handler import LinkedInHandler
from src.autonomedia.platforms.mastodon.task_handler import MastodonHandler
from src.autonomedia.platforms.x.task_handler import XHandler

logger = logging.getLogger("autonomedia.manual")


def approve_idea(idea_id: str, platform: str, verified: bool) -> None:
    """Approve an idea for a platform (set verification)."""
    asyncio.run(_set_verification(idea_id, platform, verified))
    logger.info(f"Set {platform} verification to {verified} for idea {idea_id}")


async def _set_verification(idea_id: str, platform: str, verified: bool) -> None:
    from src.autonomedia.core.database import async_set_verification

    await async_set_verification(idea_id, platform, verified)


async def run_one_shot(idea_id: str, platforms: list[str]) -> None:
    """One-shot posting for the idea on each platform."""
    idea = await async_get_idea(idea_id)
    if not idea:
        logger.error(f"Idea {idea_id} not found")
        return

    base_content = idea["base_content"]
    reference_link = idea.get("link_url")

    # Generate rewrites
    rewrites = {}
    for platform in platforms:
        rewrites[platform] = rewrite_for_platform(
            base_content, platform, reference_link
        )

    # For each platform, post using its handler
    for platform in platforms:
        logger.info(f"Posting idea {idea_id} to {platform}")
        try:
            # Use platform handler
            handler_map: dict[
                str, type[LinkedInHandler] | type[MastodonHandler] | type[XHandler]
            ] = {
                "linkedin": LinkedInHandler,
                "mastodon": MastodonHandler,
                "x": XHandler,
            }
            handler_class = handler_map.get(platform)
            if not handler_class:
                logger.error(f"No handler for platform {platform}")
                await async_update_idea_status(
                    idea_id,
                    "failed",
                    {platform: {"error": f"No handler for {platform}"}},
                )
                continue

            # Use env vars for auth
            browser_data_dir = os.getenv(
                f"{platform.upper()}_BROWSER_DATA_DIR", "runtime/profiles"
            )
            auth_token = os.getenv(f"{platform.upper()}_AUTH_TOKEN")

            handler = handler_class(
                browser_data_dir, task_id=idea_id, auth_token=auth_token
            )
            res = await handler.post(rewrites[platform], options={"platform": platform})
            success = res.get("success", False)
            url = res.get("url")

            if success:
                await async_mark_posted(idea_id, platform, url or "")
                await async_record_post(idea_id, platform, True, url=url)
                logger.info(f"Success posting to {platform}: {url or 'no url'}")
            else:
                err_msg = res.get("error", "Unknown posting failure")
                await async_record_post(idea_id, platform, False, error=err_msg)
                await async_update_idea_status(
                    idea_id, "failed", {platform: {"error": err_msg}}
                )
                logger.error(f"Failed posting to {platform}: {err_msg}")

        except Exception as e:
            logger.exception(f"Error posting idea {idea_id} to {platform}: {e}")
            try:
                await async_record_post(idea_id, platform, False, error=str(e))
                await async_update_idea_status(
                    idea_id, "failed", {platform: {"error": str(e)}}
                )
            except Exception:
                pass


async def main(args: argparse.Namespace) -> None:
    """Main entry point with async DB."""
    # Initialize DB (ensure tables exist)
    await async_init_db()

    if getattr(args, "create", False):
        # Create a new idea
        from src.autonomedia.core.database import store_idea

        idea_id = store_idea(
            args.topic,
            args.content or "",
            args.platforms or ["mastodon"],
        )
        logger.info(f"Created idea {idea_id}")

    if getattr(args, "one_shot", False) and args.idea_id:
        await run_one_shot(args.idea_id, args.platforms or [])

    if getattr(args, "post", False) and args.idea_id:
        await run_one_shot(args.idea_id, args.platforms or [])


def parse_args() -> None:
    parser = argparse.ArgumentParser(description="One-shot posting for an idea")
    subparsers = parser.add_subparsers(dest="command")

    # create command
    create_p = subparsers.add_parser("create")
    create_p.add_argument("topic")
    create_p.add_argument("content", nargs="?", default="")
    create_p.add_argument("platforms", nargs="*", default=[])
    create_p.set_defaults(func=lambda args: asyncio.run(main(args)), create=True)

    # one-shot command
    post_p = subparsers.add_parser("post-one-shot")
    post_p.add_argument("idea_id")
    post_p.add_argument("platforms", nargs="*", default=[])
    post_p.set_defaults(func=lambda args: asyncio.run(main(args)), one_shot=True)

    # post command (direct)
    post_direct_p = subparsers.add_parser("post")
    post_direct_p.add_argument("idea_id")
    post_direct_p.add_argument("platforms", nargs="*", default=[])
    post_direct_p.set_defaults(func=lambda args: asyncio.run(main(args)), post=True)

    args = parser.parse_args()
    if hasattr(args, "func"):
        args.func(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    parse_args()
