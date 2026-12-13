"""Threads composer handler."""

from typing import Any

from autonomedia.browser.provider import BrowserProvider
from autonomedia.core.config import settings
from autonomedia.core.platform.base import PlatformHandler


class ThreadsHandler(PlatformHandler):
    """Type a stored draft into Threads' composer; publish stays in ``publish``."""

    CHARACTER_LIMITS = {"post": 500, "reply": 500}
    FIELD_LIMITS = {
        "tags": {"max_count": 1, "max_length": 50},
        "description": {"max_length": 500},
    }
    LIMIT = 500
    COMPOSER_PLACEHOLDERS = ("Start a thread...", "What's new?", "Write something")
    CLASSIC_COMPOSER_SELECTOR = "div[contenteditable='true']"

    def format_post(
        self, content: str, tags: list[str], link: str | None = None
    ) -> str:
        parts = [" ".join(content.split()).strip()]
        if tags:
            parts.append(" ".join(tags))
        if link:
            parts.append(link.strip())
        body = parts[0]
        suffix = " ".join(part for part in parts[1:] if part)
        suffix = f" {suffix}" if suffix else ""
        if len(body) + len(suffix) <= self.LIMIT:
            return body + suffix
        room = max(0, self.LIMIT - len(suffix) - 3)
        return body[:room].rstrip() + "..." + suffix

    async def find_composer(self, page: Any) -> Any:
        for placeholder in self.COMPOSER_PLACEHOLDERS:
            composer = page.get_by_placeholder(placeholder)
            if await composer.count():
                return composer.first
        classic = page.locator(self.CLASSIC_COMPOSER_SELECTOR)
        if await classic.count():
            return classic.first
        raise ValueError("Compose area not found")

    async def compose(
        self, content: str, options: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        options = options or {}
        self.ensure_profile()
        self.log_event(f"Composing on Threads: {content[:50]}...")
        async with BrowserProvider(
            self.browser_data_dir, task_id=self.task_id
        ) as context:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(settings.platform_url("threads"))
            await self.random_delay(1.0, 3.0)
            composer = await self.find_composer(page)
            await self.type_like_human(composer, content)
            evidence = await self.capture_compose_evidence(
                composer, page, text=content, options=options
            )
            self.log_event(
                "Draft typed; no submit performed "
                f"(matches={evidence['text_matches']}, "
                f"evidence={evidence['evidence_path']})"
            )
        return {
            "status": "composed",
            "content": content,
            "platform": "threads",
            "character_count": len(content),
            **evidence,
        }

    async def get_rate_limit_status(self) -> dict:
        return {
            "platform": "threads",
            "remaining": None,
            "limit": None,
            "reset_time": None,
            "note": "Publish is gated by PUBLISH_ENABLED and PUBLISH_PLATFORMS.",
        }
