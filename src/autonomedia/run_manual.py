"""Manual one-shot posting for a topic."""

import argparse
import asyncio
import logging
import os
from collections.abc import Sequence

from autonomedia.ai.rewrites import rewrite_for_platform
from autonomedia.core.database import (
    async_approve_idea,
    async_get_idea,
    async_init_db,
    async_mark_posted,
    async_record_post,
    async_update_idea_status,
)
from autonomedia.core.logging import configure_logging
from autonomedia.platforms.linkedin.task_handler import LinkedInHandler
from autonomedia.platforms.mastodon.task_handler import MastodonHandler
from autonomedia.platforms.x.task_handler import XHandler

logger = logging.getLogger("autonomedia.manual")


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

    if args.command == "approve":
        verified = not args.unverify
        try:
            idea = await async_approve_idea(args.idea_id, args.platform, verified)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        if idea is None:
            raise SystemExit(f"Idea {args.idea_id} not found")
        logger.info(
            f"Set {args.platform} verification to {verified} for idea "
            f"{args.idea_id}; status {idea['status']}"
        )
        return

    if args.command == "create":
        # Create a new idea
        from autonomedia.core.database import store_idea

        idea_id = store_idea(
            args.topic,
            args.content or "",
            args.platforms or ["mastodon"],
        )
        logger.info(f"Created idea {idea_id}")
        return

    await run_one_shot(args.idea_id, args.platforms)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autonomedia.run_manual",
        description="Approve ideas and post them once, bypassing the scheduler.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    approve_p = subparsers.add_parser(
        "approve", help="Set per-platform verification for an idea"
    )
    approve_p.add_argument("idea_id")
    approve_p.add_argument("platform")
    approve_p.add_argument(
        "--unverify",
        action="store_true",
        help="Revoke the platform instead of approving it",
    )

    create_p = subparsers.add_parser("create", help="Create an idea")
    create_p.add_argument("topic")
    create_p.add_argument("content", nargs="?", default="")
    create_p.add_argument("platforms", nargs="*", default=[])

    for name in ("post-one-shot", "post"):
        post_p = subparsers.add_parser(name, help="Post an idea once")
        post_p.add_argument("idea_id")
        post_p.add_argument("platforms", nargs="*", default=[])

    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


if __name__ == "__main__":
    configure_logging()
    asyncio.run(main(parse_args()))
