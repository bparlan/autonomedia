import asyncio
import logging
import random
from typing import Any

from playwright.async_api import async_playwright

from autonomedia.browser.session import fingerprint, read_session
from autonomedia.core.config import PROJECT_ROOT

FAILURE_DIR = PROJECT_ROOT / "storage" / "screenshots"

logger = logging.getLogger("browser_provider")

# A browser that stopped responding must not keep an operator request pending
# forever. The deadline is stricter than the connect polling window so cleanup
# reports a result instead of leaking an orphaned process silently.
CLOSE_TIMEOUT_SECONDS = 10.0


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

        try:
            self.context = await self.playwright.chromium.launch_persistent_context(
                user_data_dir=self.browser_data_dir,
                headless=self.headless if self.headless is not None else False,
                viewport=descriptor["viewport"],
                user_agent=descriptor["user_agent"],
                args=[
                    "--disable-blink-features=AutomationControlled",
                ],
            )
        except Exception:
            await self._stop_playwright()
            raise
        return self.context

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            try:
                await asyncio.wait_for(
                    self._capture_failure(exc_val), timeout=CLOSE_TIMEOUT_SECONDS
                )
            except TimeoutError:
                logger.warning(
                    "Browser failure capture timed out after %.0fs",
                    CLOSE_TIMEOUT_SECONDS,
                )
            except Exception:
                logger.exception("Failed to capture browser failure artifacts")

        if self.context is not None:
            try:
                await asyncio.wait_for(
                    self.context.close(), timeout=CLOSE_TIMEOUT_SECONDS
                )
            except TimeoutError:
                logger.warning(
                    "Browser context close timed out after %.0fs; "
                    "leaving the process to the OS",
                    CLOSE_TIMEOUT_SECONDS,
                )
            except Exception:
                logger.exception("Failed to close browser context")

        await self._stop_playwright()

    async def _stop_playwright(self) -> None:
        if self.playwright is None:
            return
        try:
            await asyncio.wait_for(
                self.playwright.stop(), timeout=CLOSE_TIMEOUT_SECONDS
            )
        except TimeoutError:
            logger.warning(
                "Playwright stop timed out after %.0fs; leaving the process to the OS",
                CLOSE_TIMEOUT_SECONDS,
            )
        except Exception:
            logger.exception("Failed to stop Playwright")

    async def _capture_failure(self, exception):
        """Captures screenshots and logs on failure."""
        if self.task_id and self.context and self.context.pages:
            FAILURE_DIR.mkdir(parents=True, exist_ok=True)
            screenshot_path = str(FAILURE_DIR / f"{self.task_id}_failure.png")
            await self.context.pages[0].screenshot(path=screenshot_path)
            logger.error(
                f"Captured failure artifacts for {self.task_id} at {screenshot_path}"
            )
        else:
            logger.error(f"Failed to capture artifacts: {exception}")
