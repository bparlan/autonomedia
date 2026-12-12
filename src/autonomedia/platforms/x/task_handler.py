"""X (Twitter) platform handler."""

import logging
import random
import re
from typing import Any

from autonomedia.browser.provider import BrowserProvider
from autonomedia.core.config import settings
from autonomedia.core.platform.base import PlatformHandler

logger = logging.getLogger("x_handler")


class XHandler(PlatformHandler):
    """Handler for X (Twitter) posting."""

    CHARACTER_LIMIT = 280
    CHARACTER_LIMITS = {"tweet": 280, "thread": 1000, "reply": 1000}
    FIELD_LIMITS = {
        "hashtags": {"max_count": 3, "max_length": 25},
        "mentions": {"max_count": 1, "max_length": 50},
    }
    MAX_RETRIES = 3
    BASE_DELAY = 2.0  # seconds

    def __init__(
        self,
        browser_data_dir: str,
        task_id: str | None = None,
    ):
        super().__init__(browser_data_dir, task_id)
        self.x_url = settings.X_URL if hasattr(settings, "X_URL") else "https://x.com"

    def _get_random_ua_for_browser(self) -> str:
        """Selects a random user agent from BrowserProvider's list."""
        # Accessing USER_AGENTS directly from BrowserProvider class
        return random.choice(BrowserProvider.USER_AGENTS)

    def truncate_tweet(self, content: str, article_link: str | None = None) -> str:
        """Truncate content to 280 characters with ellipsis, preserving the
        article link."""
        if article_link:
            # Calculate available space for content, excluding link and ellipsis
            # Subtract 4 for ellipsis "..." and space " " before the link
            available_space = self.CHARACTER_LIMIT - len(article_link) - 4
        else:
            # If no link, allow full 280 characters minus ellipsis
            available_space = self.CHARACTER_LIMIT - 3  # 3 for "..."

        if len(content) > available_space:
            truncated_content = content[:available_space]
            return truncated_content.rstrip() + "..."
        else:
            return content

    def extract_hashtags(self, content: str) -> list[str]:
        """Extract hashtags from content.

        Rules:
        - Max 3 hashtags
        - Format: #Hashtag (camelCase)
        - No duplicates
        """
        # Extract hashtags
        hashtags = re.findall(r"#(\w+)", content)

        # Deduplicate and limit
        seen = set()
        formatted_hashtags = []

        for tag in hashtags[: self.FIELD_LIMITS["hashtags"]["max_count"]]:
            if tag in seen:
                continue
            seen.add(tag)

            # Format: #Hashtag (camelCase)
            formatted_tag = f"#{tag[0].upper()}{tag[1:]}"
            formatted_hashtags.append(formatted_tag)

        return formatted_hashtags

    def preserve_hook(self, content: str) -> str:
        """Preserve the first line as a strong hook."""
        lines = content.split("\n", 1)
        if len(lines) > 1:
            return lines[0] + " " + lines[1]
        return content

    def preserve_article_link(
        self, content: str, article_link: str | None = None
    ) -> str:
        """Preserve article link at the end of the tweet."""
        if not article_link:
            return content

        # Ensure link is at the end
        link = f"\n\n{article_link}"
        return content.rstrip() + link

    def format_tweet(
        self, content: str, hashtags: list[str], article_link: str | None = None
    ) -> str:
        """Format X tweet with hook, hashtags, and article link, respecting
        character limits.

        Args:
            content: The main content of the tweet.
            hashtags: A list of hashtags to include.
            article_link: The URL of the article to append.

        Returns:
            The formatted tweet string, truncated if necessary.
        """
        # 1. Apply hook to content to ensure the first line is prominent.
        processed_content = self.preserve_hook(content)

        # 2. Append hashtags, ensuring a space before them.
        if hashtags:
            # Format hashtags as: #Tag1 #Tag2
            # The character limit will be checked after all components are added.
            processed_content += " " + " ".join(hashtags)

        # 3. Append article link if provided.
        # preserve_article_link adds necessary newlines and handles trailing content.
        if article_link:
            processed_content = self.preserve_article_link(
                processed_content, article_link
            )

        # 4. Truncate the entire combined string to fit the character limit.
        # truncate_tweet handles adding ellipsis and ensuring the final string is
        # within the limit.
        formatted_tweet = self.truncate_tweet(processed_content)
        return formatted_tweet

    async def get_rate_limit_status(self) -> dict:
        """Get rate limit status for X (Twitter).

        X API has a 300 tweets per 3 hours limit.
        Returns configured limits when no active session available.
        """
        return {
            "platform": "x",
            "remaining": 300,
            "limit": 300,
            "window_seconds": 10800,
            "reset_time": None,
            "note": "X has 300 tweets per 3-hour window limit",
        }

    async def compose(
        self, content: str, options: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Open X, type the stored draft verbatim into the composer, and stop.

        Formatting happens once in ``render_draft``; this method never re-formats
        or normalizes, so the composer receives exactly the stored draft.
        No send control is located or clicked, so this cannot publish.
        """
        options = options or {}
        text = content

        self.ensure_profile()
        self.log_event(f"Composing on X: {text[:50]}...")

        async with BrowserProvider(
            self.browser_data_dir, task_id=self.task_id
        ) as context:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(self.x_url)
            await self.random_delay(1.0, 2.5)
            composer = page.locator(
                "[data-testid='tweetTextarea_0'], div[contenteditable='true']"
            ).first
            await composer.wait_for(state="visible", timeout=20000)
            await self.random_delay(0.4, 1.2)
            await self.type_like_human(composer, text)
            evidence = await self.capture_compose_evidence(
                composer, page, text=text, options=options
            )
            self.log_event(
                "Draft typed; no submit performed "
                f"(matches={evidence['text_matches']}, "
                f"evidence={evidence['evidence_path']})"
            )

        return {
            "status": "composed",
            "content": text,
            "platform": "x",
            "character_count": len(text),
            **evidence,
        }
