"""LinkedIn platform handler."""

import asyncio
import logging
import random
import re
from typing import Any

from autonomedia.browser.provider import BrowserProvider
from autonomedia.core.platform.base import PlatformHandler
from autonomedia.core.platform.proof import find_post_link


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


def _split_title(content: str) -> tuple[str, str]:
    """Return the first non-empty line as a title and the rest as a summary."""
    lines = [line for line in content.strip().splitlines() if line.strip()]
    if not lines:
        return "", ""
    return lines[0].strip(), "\n".join(lines[1:]).strip()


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

    # The feed renders no editor until the operator-facing "Start a post"
    # control opens the share dialog, so compose has to click that first.
    COMPOSER_TRIGGERS = (
        "button[aria-label='Start a post']",
        "div[role='button'][aria-label='Start a post']",
        ".share-box-feed-entry__trigger",
    )

    COMPOSER_EDITORS = (
        "div[role='dialog'] div[role='textbox'][contenteditable='true']",
        "div[role='dialog'] div[aria-label='Text editor for creating content']",
        "div[role='dialog'] div[contenteditable='true']",
        "textarea[aria-label='Post editor']",
        "div[contenteditable='true']",
    )
    # The publish path probes these after clicking Post to detect a click that
    # did not land. Only dialog-scoped shapes count: a background editor must
    # not masquerade as the composer that is still open.
    COMPOSER_PLACEHOLDERS: tuple[str, ...] = ()
    CLASSIC_COMPOSER_SELECTOR = (
        "div[role='dialog'] div[role='textbox'][contenteditable='true'], "
        "div[role='dialog'] div[contenteditable='true'], "
        "textarea[aria-label='Post editor']"
    )

    # Your own posts on /in/<slug>/recent-activity/all/ carry no feed link,
    # only an analytics link with the activity URN (read Dec 2026); the post
    # itself lives at /feed/update/urn:li:<kind>:<id>/.
    POST_URN = re.compile(r"urn:li:(activity|share|ugcPost):(\d+)")

    async def published_link(self, page: Any, handle: str, body: str) -> str | None:
        base = get_settings().platform_url("linkedin").rstrip("/")
        slug = re.search(r"/in/([^/?#]+)", handle or "")
        if not slug:
            return None
        href = await find_post_link(
            page,
            f"{base}/in/{slug.group(1)}/recent-activity/all/",
            body,
            r"urn:li:(?:activity|share|ugcPost):\d+",
            # Each post is a list item (Dec 2026). A new post has no link until
            # its analytics link appears, so look no further than its own item.
            container="[role=listitem]",
        )
        match = self.POST_URN.search(href or "")
        if not match:
            return None
        return f"{base}/feed/update/urn:li:{match.group(1)}:{match.group(2)}/"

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
        self, content: str, tags: list[str], link: str | None = None
    ) -> str:
        """Format the draft for LinkedIn: title line, body, then ``#tag`` list.

        The first non-empty line becomes the title; the remainder is the body.
        ``link`` is accepted for contract symmetry but not appended: LinkedIn
        renders pasted URLs through its own unfurl, so it is dropped here.
        """
        title, summary = _split_title(content)
        lines = []

        # Add title
        if title:
            lines.append(title)

        # Add summary, preserving paragraph breaks
        if summary:
            lines.append(summary)

        # Add the article link before the tag list so unfurls do not swallow it.
        if link:
            lines.append(link.strip())

        # Add tags if any
        if tags:
            # Format tags as comma-separated, prefixed with '#'
            formatted_tags = ", ".join(
                [tag if tag.startswith("#") else f"#{tag}" for tag in tags]
            )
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

    async def _visible_composer(self, page: Any) -> Any | None:
        """Return a visible composer editor without waiting, or ``None``."""
        for selector in self.COMPOSER_EDITORS:
            locator = page.locator(selector).first
            try:
                if await locator.count() and await locator.is_visible():
                    return locator
            except Exception:
                continue
        return None

    async def _open_composer(self, page: Any) -> bool:
        """Click LinkedIn's "Start a post" control; ``False`` when it is absent.

        The trigger is a button or a role=button container depending on the
        LinkedIn build, so every shape is tried before giving up.
        """
        for selector in self.COMPOSER_TRIGGERS:
            trigger = page.locator(selector).first
            try:
                if await trigger.count() and await trigger.is_visible():
                    await trigger.click()
                    return True
            except Exception:
                continue
        try:
            trigger = page.get_by_role(
                "button", name=re.compile(r"start a post", re.IGNORECASE)
            ).first
            if await trigger.count() and await trigger.is_visible():
                await trigger.click()
                return True
        except Exception:
            pass
        return False

    async def _wait_for_composer(
        self, page: Any, timeout_ms: int = 20000
    ) -> Any | None:
        """Wait for any composer editor to become visible, then return it."""
        combined = ", ".join(self.COMPOSER_EDITORS)
        try:
            await page.wait_for_selector(combined, state="visible", timeout=timeout_ms)
        except Exception:
            return None
        return await self._visible_composer(page)

    async def find_composer(self, page: Any) -> Any:
        """Open LinkedIn's share dialog and return its editor.

        The feed itself has no editable area, so the publish path needs this
        trigger click before typing. No submit control is touched here.
        """
        editor = await self._visible_composer(page)
        if editor is None and await self._open_composer(page):
            await self.random_delay(0.6, 1.4)
            editor = await self._wait_for_composer(page)
        if editor is None:
            raise ValueError("LinkedIn compose area not found")
        return editor

    async def compose(
        self, content: str, options: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Open LinkedIn, type the stored draft verbatim into the composer, and stop.

        The feed shows no editor until "Start a post" is clicked, so this opens
        the share dialog first and then types. Formatting happens once in
        ``render_draft``; this method never re-formats or normalizes, so the
        composer receives exactly the stored draft. No post control is located
        or clicked, so this cannot publish.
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
            editor = await self._visible_composer(page)
            if editor is None:
                if await self._open_composer(page):
                    await self.random_delay(0.6, 1.4)
                    editor = await self._wait_for_composer(page)
                else:
                    self.log_event(
                        "LinkedIn start-post control not found", level="warning"
                    )
            if editor is None:
                raise ValueError("LinkedIn compose area not found")
            await editor.click()
            await self.random_delay(0.4, 1.2)
            await self.type_like_human(editor, text)
            evidence = await self.capture_compose_evidence(
                editor, page, text=text, options=options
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
