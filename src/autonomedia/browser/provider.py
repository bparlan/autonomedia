import asyncio
import logging
import random
from typing import Any

from playwright.async_api import async_playwright

from autonomedia.browser.session import fingerprint, read_session

logger = logging.getLogger("browser_provider")


class BrowserProvider:
    """Launch one persistent browser context for a platform profile.

    The user agent and viewport come from the profile's ``session.json`` when
    it exists, and from the host fingerprint otherwise: one machine always
    presents the same descriptor. Only timing jitter stays random.
    """

    def __init__(
        self,
        browser_data_dir: str,
        task_id: str | None = None,
        user_agent: str | None = None,
        viewport: dict[str, int] | None = None,
        headless: bool | None = None,
    ):
        self.browser_data_dir = browser_data_dir
        self.task_id = task_id
        self.user_agent = user_agent
        self.viewport = viewport
        # None means the operator's default: a visible window, so the click can
        # be watched. The publish E2E server runs headless.
        self.headless = headless
        self.context = None
        self.playwright = None

    def _descriptor(self) -> dict[str, Any]:
        """Resolve the fingerprint: explicit args, then session, then host."""
        session = read_session(self.browser_data_dir) or {}
        defaults = fingerprint()
        user_agent = (
            self.user_agent or session.get("user_agent") or defaults["user_agent"]
        )
        viewport = self.viewport or session.get("viewport") or defaults["viewport"]
        return {"user_agent": user_agent, "viewport": viewport}

    async def _human_delay(self) -> None:
        """Randomized delay to simulate human timing."""
        await asyncio.sleep(random.uniform(0.5, 2.5))

    async def __aenter__(self):
        self.playwright = await async_playwright().start()
        descriptor = self._descriptor()
        logger.info(
            f"Launching browser with viewport {descriptor['viewport']} and user agent "
            f"{descriptor['user_agent']}"
        )

        self.context = await self.playwright.chromium.launch_persistent_context(
            user_data_dir=self.browser_data_dir,
            headless=self.headless if self.headless is not None else False,
            viewport=descriptor["viewport"],
            user_agent=descriptor["user_agent"],
            args=[
                "--disable-blink-features=AutomationControlled",
            ],
        )
        return self.context

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            # Note: Removed the incorrect 'user_agent=selected_user_agent' line here.
            await self._capture_failure(exc_val)

        await self.context.close()
        await self.playwright.stop()

    async def _capture_failure(self, exception):
        """Captures screenshots and logs on failure."""
        if self.task_id and self.context and self.context.pages:
            screenshot_path = f"storage/screenshots/{self.task_id}_failure.png"
            await self.context.pages[0].screenshot(path=screenshot_path)
            logger.error(
                f"Captured failure artifacts for {self.task_id} at {screenshot_path}"
            )
        else:
            logger.error(f"Failed to capture artifacts: {exception}")
