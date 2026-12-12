"""LinkedIn platform handler."""

import asyncio
import logging
import random
import re
from typing import Any

from autonomedia.browser.provider import BrowserProvider
from autonomedia.core.platform.base import PlatformHandler


# Lazy import to avoid circular dependency
def _get_settings():
    from autonomedia.core.config import settings

    return settings


settings = None


def get_settings():
    global settings
    if settings is None:
        settings = _get_settings()
    return settings


logger = logging.getLogger("linkedin_handler")

JITTER_FACTOR = 0.1


class LinkedInHandler(PlatformHandler):
    """Handler for LinkedIn posting."""

    CHARACTER_LIMITS = {
        "title": 300,
        "summary": 3000,
        "comments": 1000,
    }

    FIELD_LIMITS = {
        "title": {"max_length": 300, "has_period": False},
        "summary": {"max_length": 3000, "has_period": True},
        "tags": {"max_count": 5, "max_length": 25},
    }

    def __init__(
        self,
        browser_data_dir: str,
        task_id: str | None = None,
    ):
        super().__init__(browser_data_dir, task_id)
        self.linkedin_url = (
            get_settings().LINKEDIN_URL
            if hasattr(get_settings(), "LINKEDIN_URL")
            else "https://www.linkedin.com"
        )

    async def _human_like_scroll(self, page):
        """Simulate human-like scrolling behavior."""
        scroll_times = random.randint(2, 4)
        for _ in range(scroll_times):
            await asyncio.sleep(random.uniform(0.5, 2.0))
            scroll_distance = random.randint(200, 800)
            await page.evaluate(f"window.scrollBy(0, {scroll_distance});")
            await asyncio.sleep(random.uniform(0.5, 2.0))

    def extract_title(self, content: str) -> str:
        """Extract title from content (max 300 chars), removing trailing period."""
        title = content.strip()

        # Truncate to the maximum allowed length
        if len(title) > self.FIELD_LIMITS["title"]["max_length"]:
            title = title[: self.FIELD_LIMITS["title"]["max_length"]]

        # Remove trailing period if it exists, as per LinkedIn rules
        if title.endswith("."):
            title = title[:-1]

        return title.strip()

    def extract_summary(self, content: str) -> str:
        """Extract summary from remaining content (max 3000 chars)."""
        # For now, just return the content stripped, limited to 3000 chars
        summary = content.strip()
        if len(summary) > self.FIELD_LIMITS["summary"]["max_length"]:
            summary = summary[: self.FIELD_LIMITS["summary"]["max_length"]]
        return summary

    def extract_tags(self, content: str) -> list[str]:
        """Extract up to 5 unique tags (max 25 chars each) from content."""
        # Regex to find words following a '#'
        tags_found = re.findall(r"#(\w+)", content)

        unique_tags = []
        for tag in tags_found:
            # Check character limit and uniqueness
            if (
                len(tag) <= self.FIELD_LIMITS["tags"]["max_length"]
                and tag not in unique_tags
            ):
                unique_tags.append(tag)
                # Stop if we have reached the maximum number of tags
                if len(unique_tags) >= self.FIELD_LIMITS["tags"]["max_count"]:
                    break

        return unique_tags

    def format_post(
        self, title: str, summary: str, tags: list[str], article_link: str | None = None
    ) -> str:
        """Format LinkedIn post with title, summary, and tags."""
        lines = []

        # Add title
        if title:
            lines.append(title)

        # Add summary, preserving paragraph breaks
        if summary:
            lines.append(summary)

        # Add tags if any
        if tags:
            # Format tags as comma-separated, prefixed with '#'
            formatted_tags = ", ".join([f"#{tag}" for tag in tags])
            lines.append(formatted_tags)

        # Use "\n" for newlines, which LinkedIn typically handles for paragraphs.
        return "\n".join(lines)

    async def get_rate_limit_status(self) -> dict:
        """Get rate limit status for LinkedIn.

        LinkedIn API has a 100 requests per hour limit.
        Returns configured limits when no active API call available.
        """
        return {
            "platform": "linkedin",
            "remaining": 100,
            "limit": 100,
            "window_seconds": 3600,
            "reset_time": None,
            "note": "LinkedIn has 100 posts per hour limit",
        }

    async def compose(
        self, content: str, options: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Open LinkedIn, type the stored draft verbatim into the composer, and stop.

        Formatting happens once in ``render_draft``; this method never re-formats
        or normalizes, so the composer receives exactly the stored draft.
        No post control is located or clicked, so this cannot publish.
        """
        options = options or {}
        text = content

        self.ensure_profile()
        self.log_event(f"Composing on LinkedIn: {text[:50]}...")

        async with BrowserProvider(
            self.browser_data_dir, task_id=self.task_id
        ) as context:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(self.linkedin_url)
            await self.random_delay(1.0, 3.0)
            composer = page.locator("textarea[aria-label='Post editor']")
            if await composer.count() == 0:
                composer = page.locator("div[contenteditable='true']")
            if await composer.count() == 0:
                raise ValueError("LinkedIn compose area not found")
            await self.random_delay(0.4, 1.2)
            await self.type_like_human(composer.first, text)
            evidence = await self.capture_compose_evidence(
                composer.first, page, text=text, options=options
            )
            self.log_event(
                "Draft typed; no submit performed "
                f"(matches={evidence['text_matches']}, "
                f"evidence={evidence['evidence_path']})"
            )

        return {
            "status": "composed",
            "content": text,
            "platform": "linkedin",
            "character_count": len(text),
            **evidence,
        }
