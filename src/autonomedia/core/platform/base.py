"""Abstract base class for platform handlers."""

import asyncio
import logging
import os
import random
import re
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("platform_base")

EVIDENCE_DIR = Path("storage/screenshots")
DEFAULT_HOLD_SECONDS = 5.0


class ProfileMissing(RuntimeError):
    """No persistent browser profile exists for this platform."""


class PostingDisabled(RuntimeError):
    """Publishing is not implemented: the runtime only composes drafts."""


class PlatformHandler(ABC):
    """Abstract base class for platform-specific handlers.

    Provides common functionality:
    - BrowserProvider integration with anti-detection
    - Structured logging with timestamps
    - Retry logic with exponential backoff
    - Human-like delays for anti-detection
    - Content normalization
    """

    # Platform-specific constants (default values, can be overridden)
    CHARACTER_LIMITS: dict[str, int] = {
        "max_length": 280,
        "title_length": 200,
        "summary_length": 3000,
    }

    FIELD_LIMITS: dict[str, dict[str, int]] = {
        "tags": {
            "max_count": 5,
            "max_length": 25,
        },
        "description": {
            "max_length": 3000,
        },
    }

    def __init__(self, browser_data_dir: str, task_id: str | None = None):
        """Initialize platform handler.

        Args:
            browser_data_dir: Directory for browser profile data
            task_id: Optional task identifier for logging
        """
        self.browser_data_dir = browser_data_dir
        self.task_id = task_id
        self._retry_count = 0
        self._max_retries = 3
        self._base_delay = 1.0
        self._max_delay = 30.0
        self._exponential_base = 2.0

    def log_event(self, message: str, level: str = "info", **kwargs):
        """Log structured event with timestamp, task ID, and platform name.

        Args:
            message: Log message
            level: Log level (info, warning, error, etc.)
            **kwargs: Additional metadata to include in log
        """

        getattr(logger, level)(
            f"{message} | platform={self.get_platform_name()} | task_id={self.task_id}"
        )

    async def with_retry(self, func, *args, **kwargs) -> Any:
        """Execute function with exponential backoff and retry logic.

        Args:
            func: Async function to execute
            *args: Arguments for the function
            **kwargs: Keyword arguments for the function

        Returns:
            Result of the function

        Raises:
            Exception: If all retry attempts fail
        """
        for attempt in range(self._max_retries):
            try:
                self._retry_count = attempt
                return await func(*args, **kwargs)
            except Exception as e:
                if attempt == self._max_retries - 1:
                    raise
                delay = self._base_delay * (self._exponential_base**attempt)
                delay = min(delay, self._max_delay)
                delay += random.uniform(0, 0.5)  # Add jitter
                self.log_event(
                    f"Attempt {attempt + 1}/{self._max_retries} failed: "
                    f"{str(e)}. Retrying in {delay:.2f}s",
                    level="warning",
                )
                await asyncio.sleep(delay)
        raise RuntimeError("Unexpected retry loop exit")

    @abstractmethod
    async def compose(
        self, content: str, options: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Open the platform composer and type the draft. Never submits.

        ``content`` is the stored draft and is typed verbatim: formatting
        happens once, in ``content.render.render_draft``, before storage.

        Args:
            content: The stored draft text
            options: Runtime knobs (``hold_seconds``); never formatting

        Returns:
            Dictionary with ``status="composed"``, the read-back
            ``observed_text``, the ``evidence_path`` and ``text_matches``
        """
        pass

    def _profile_has_state(self) -> bool:
        """True when the persistent profile dir exists and holds any file."""
        profile = Path(self.browser_data_dir)
        return profile.is_dir() and any(profile.iterdir())

    def ensure_profile(self) -> Path:
        """Return the profile dir, raising if the operator never logged in."""
        profile = Path(self.browser_data_dir)
        if not profile.is_dir() or not any(profile.iterdir()):
            raise ProfileMissing(
                f"no browser profile at {profile}; run the login flow first"
            )
        return profile

    async def validate_auth(self) -> bool:
        """Report local session evidence: a non-empty profile directory.

        Deliberately offline: no browser launch, no HTTP request, no cookie
        decryption. Used only to decide whether composing is possible.
        """
        has_state = self._profile_has_state()
        if not has_state:
            self.log_event(
                f"no profile state in {self.browser_data_dir}", level="warning"
            )
        return has_state

    async def type_like_human(self, locator: Any, text: str) -> None:
        """Type text at human speed: per-key jitter and word-boundary pauses."""
        words = text.split(" ")
        for index, word in enumerate(words):
            chunk = word if index == len(words) - 1 else f"{word} "
            await locator.press_sequentially(
                chunk, delay=random.uniform(45, 140)
            )
            if index < len(words) - 1:
                await asyncio.sleep(random.uniform(0.15, 0.6))

    async def read_composer_text(self, locator: Any) -> str:
        """Read back what the composer holds; empty string when unreadable."""
        for reader in ("inner_text", "input_value"):
            method = getattr(locator, reader, None)
            if method is None:
                continue
            try:
                text = await method()
            except Exception:
                continue
            if text:
                return text
        return ""

    def hold_seconds(self, options: dict[str, Any] | None = None) -> float:
        """Seconds the composed draft stays on screen for a human to see."""
        if options and options.get("hold_seconds") is not None:
            return float(options["hold_seconds"])
        try:
            return float(os.getenv("COMPOSE_HOLD_SECONDS", DEFAULT_HOLD_SECONDS))
        except ValueError:
            return DEFAULT_HOLD_SECONDS

    async def capture_compose_evidence(
        self,
        locator: Any,
        page: Any,
        *,
        text: str,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Prove the composer holds the draft: read it back and screenshot it."""
        observed = await self.read_composer_text(locator)
        await asyncio.to_thread(EVIDENCE_DIR.mkdir, parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        task = self.task_id or "manual"
        path = EVIDENCE_DIR / f"{task}_{self.get_platform_name()}_{stamp}.png"
        evidence_path: str | None = str(path)
        try:
            await page.screenshot(path=evidence_path)
        except Exception as exc:
            self.log_event(f"evidence screenshot failed: {exc}", level="warning")
            evidence_path = None
        hold = self.hold_seconds(options)
        if hold > 0:
            await asyncio.sleep(hold)
        return {
            "observed_text": observed,
            "evidence_path": evidence_path,
            "text_matches": " ".join(observed.split()) == " ".join(text.split()),
        }

    @abstractmethod
    async def get_rate_limit_status(self) -> dict:
        """Get rate limit status for the platform.

        Returns:
            Dict with remaining, limit, and reset_time fields
        """
        pass

    async def random_delay(self, min_delay: float = 0.5, max_delay: float = 2.5):
        """Add a randomized delay to simulate human behavior.

        Args:
            min_delay: Minimum delay in seconds
            max_delay: Maximum delay in seconds
        """
        delay = random.uniform(min_delay, max_delay)
        await asyncio.sleep(delay)

    def normalize_content(self, content: str) -> str:
        """Normalize content before posting.

        Args:
            content: Raw content to normalize

        Returns:
            Normalized content
        """
        # Strip markdown formatting
        content = content.replace("# ", "").replace("* ", "").replace("- ", "")
        content = content.replace("**", "").replace("*", "")
        content = content.replace("`", "")
        content = content.replace("[", "").replace("]", "")
        content = content.replace("~", "")
        content = content.replace("\\", "")

        # Remove excessive whitespace
        content = re.sub(r"\s+", " ", content).strip()

        return content

    def get_platform_name(self) -> str:
        """Get the platform name for routing.

        Returns:
            Platform name in lowercase
        """
        return self.__class__.__name__.replace("Handler", "").lower()

    async def _validate_session_health(
        self, page: Any, login_indicators: list | None = None
    ) -> bool:
        """Validate session health and authentication status.

        Args:
            page: Browser page object
            login_indicators: Optional list of selectors to check for login indicators

        Returns:
            True if session is healthy, False otherwise
        """
        if login_indicators is None:
            login_indicators = [re.compile(r"Log in|Sign in|Join", re.IGNORECASE)]

        try:
            login_indicators = await page.get_by_role(
                "link", name=login_indicators
            ).count()

            if login_indicators > 0:
                self.log_event(
                    "Session health check failed: Auth expired", level="error"
                )
                return False

            self.log_event("Session health verified")
            return True
        except Exception as e:
            self.log_event(f"Session health check failed: {str(e)}", level="error")
            return False
