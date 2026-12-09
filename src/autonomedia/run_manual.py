"""Manual one-shot posting for a topic."""
import argparse
import logging
import os

from src.autonomedia.ai.rewrites import rewrite_for_platform
from src.autonomedia.core.database import (
    get_idea,
    init_db,
    set_verification,
    store_idea,
    update_idea_status,
)
from src.autonomedia.platforms.linkedin.task_handler import LinkedInHandler
from src.autonomedia.platforms.mastodon.task_handler import MastodonHandler
from src.autonomedia.platforms.x.task_handler import XHandler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("autonomedia.manual")


def approve_idea(idea_id: str, platform: str, verified: bool):
    """Approve an idea for a platform (set verification)."""
    set_verification(idea_id, platform, verified)
    logger.info(f"Set {platform} verification to {verified} for idea {idea_id}")


def run_one_shot(idea_id: str, platforms: list[str]):
    """One-shot posting for the idea on each platform."""
    idea = get_idea(idea_id)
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
        browser_data_dir = os.getenv(
            f"{platform.upper()}_BROWSER_DATA_DIR", "runtime/profiles"
        )
        handler_class = {
            "mastodon": MastodonHandler,
            "linkedin": LinkedInHandler,
            "x": XHandler,
        }[platform]
        handler = handler_class(
            browser_data_dir,
            task_id=idea_id,
            auth_token=os.getenv(f"{platform.upper()}_AUTH_TOKEN"),
        )
        try:
            result = handler.post(rewrites[platform], options={})
            url = result.get("url") if isinstance(result, dict) else None
            logger.info(f"Success posting to {platform}: {url or 'no url'}")
            update_idea_status(idea_id, "posted", None)
        except Exception as e:
            logger.exception(f"Failed posting to {platform}: {e}")
            update_idea_status(
                idea_id, "failed", {platform: {"error": str(e)}}
            )


def main(args):
    # Initialize DB (ensure tables exist)
    init_db()
    idea_id = args.idea_id
    if args.create:
        if not args.topic or not args.content:
            logger.error("Topic and content required for --create")
            return
        idea_id = store_idea(args.topic, args.content, args.platforms)
        logger.info(f"Created idea {idea_id}")

    if args.link:
        logger.info(f"Reference link: {args.link}")

    run_one_shot(idea_id, args.platforms)


def parse_args():
    parser = argparse.ArgumentParser(description="One-shot posting for an idea")
    parser.add_argument(
        "--idea-id", required=True, help="Existing idea ID (use --create first)"
    )
    parser.add_argument(
        "--platforms",
        nargs="+",
        default=["mastodon", "linkedin", "x"],
        help="Platforms to post to",
    )
    parser.add_argument(
        "--create", action="store_true",
        help="Create a new idea with the given topic and content",
    )
    parser.add_argument("--topic", help="Topic for new idea")
    parser.add_argument("--content", help="Base content for new idea")
    parser.add_argument("--link", help="Optional reference link")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    main(args)