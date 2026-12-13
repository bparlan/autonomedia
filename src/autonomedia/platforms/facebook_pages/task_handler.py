"""Facebook Pages composer handler."""

from typing import Any

from autonomedia.browser.provider import BrowserProvider
from autonomedia.core.config import settings
from autonomedia.core.platform.base import PlatformHandler


class FacebookPagesHandler(PlatformHandler):
    """Type a stored draft into a Page composer; publish stays in ``publish``."""

    CHARACTER_LIMITS = {"post": 63_206, "link": 63_206}
    FIELD_LIMITS = {
        "tags": {"max_count": 5, "max_length": 50},
        "description": {"max_length": 63_206},
    }
    LIMIT = 63_206
    COMPOSER_PLACEHOLDERS = (
        "What's on your mind",
        "Write something",
        "Create post",
    )
    CLASSIC_COMPOSER_SELECTOR = (
        "div[contenteditable='true'][role='textbox'], "
        "div[contenteditable='true'], textarea"
    )

    def format_post(
        self, content: str, tags: list[str], link: str | None = None
    ) -> str:
        body = content.strip()
        parts = [body]
        if tags:
            parts.append(" ".join(tags))
        if link:
            parts.append(link.strip())
        suffix = "\n\n".join(part for part in parts[1:] if part)
        suffix = f"\n\n{suffix}" if suffix else ""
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
        self.log_event(f"Composing on Facebook Page: {content[:50]}...")
        async with BrowserProvider(
            self.browser_data_dir, task_id=self.task_id
        ) as context:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(settings.platform_url("facebook_pages"))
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
            "platform": "facebook_pages",
            "character_count": len(content),
            **evidence,
        }

    async def get_rate_limit_status(self) -> dict:
        return {
            "platform": "facebook_pages",
            "remaining": None,
            "limit": None,
            "reset_time": None,
            "note": "Publish is gated by PUBLISH_ENABLED and PUBLISH_PLATFORMS.",
        }
