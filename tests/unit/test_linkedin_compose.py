"""LinkedIn compose: open the share dialog, type the draft, never publish.

The live feed renders no editor until the operator clicks "Start a post", so
``compose`` has to open the share dialog first. These doubles model exactly
that feed: no editor before the trigger, a dialog editor after it, and a
publish control that must stay untouched.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from autonomedia.core.platform import base as platform_base
from autonomedia.platforms.linkedin import task_handler as linkedin

DRAFT = "Launch thoughts\nsecond line #Build"

START_SELECTOR = "button[aria-label='Start a post']"
DIALOG_EDITOR = "div[role='dialog'] div[role='textbox'][contenteditable='true']"
PUBLISH_SELECTOR = "button[aria-label='Post']"

PUBLISH_TARGET = re.compile(r"post|submit|publish|share now|done", re.IGNORECASE)


def _write_png(path: str) -> None:
    Path(path).write_bytes(b"png")


class FakeLocator:
    """One feed element: its visibility depends on the page state it models."""

    def __init__(
        self,
        page: FakePage,
        *,
        kind: str,
        selector: str = "",
        role: str = "",
        name: str = "",
    ) -> None:
        self.page = page
        self.kind = kind
        self.selector = selector
        self.role = role
        self.name = name
        self.clicked = False
        self.chunks: list[str] = []

    def _visible(self) -> bool:
        if self.kind == "trigger":
            return self.page.trigger_present
        if self.kind in {"editor", "publish"}:
            return self.page.dialog_open
        return False

    def target(self) -> str:
        """Everything the click identifies, for the publish-safety sweep."""
        return " ".join(part for part in (self.selector, self.role, self.name) if part)

    async def count(self) -> int:
        return 1 if self._visible() else 0

    async def is_visible(self) -> bool:
        return self._visible()

    async def click(self) -> None:
        if not self._visible():
            raise AssertionError(f"clicked an invisible target: {self.target()}")
        self.clicked = True
        self.page.clicks.append(self)
        if self.kind == "trigger":
            self.page.dialog_open = True

    async def press_sequentially(self, chunk: str, delay: float) -> None:
        if self.kind != "editor":
            raise AssertionError(f"typed into {self.kind}: {self.target()}")
        self.chunks.append(chunk)

    async def inner_text(self) -> str:
        return "".join(self.chunks)


class LocatorQuery:
    """Playwright locator-query double whose ``first`` is the modelled element."""

    def __init__(self, locator: FakeLocator) -> None:
        self.first = locator


class FakePage:
    """LinkedIn feed double: editor and publish control only inside the dialog."""

    def __init__(self, *, trigger_present: bool = True) -> None:
        self.trigger_present = trigger_present
        self.dialog_open = False
        self.clicks: list[FakeLocator] = []
        self.screenshots: list[str] = []
        self.trigger = FakeLocator(self, kind="trigger", selector=START_SELECTOR)
        self.editor = FakeLocator(self, kind="editor", selector=DIALOG_EDITOR)
        self.publish = FakeLocator(self, kind="publish", selector=PUBLISH_SELECTOR)
        self.role_trigger = FakeLocator(
            self, kind="absent", role="button", name="Start a post"
        )
        self.absent = FakeLocator(self, kind="absent")

    async def goto(self, url: str) -> None:
        self.url = url
        self.dialog_open = False

    def locator(self, selector: str) -> LocatorQuery:
        if selector == START_SELECTOR:
            return LocatorQuery(self.trigger)
        if selector in linkedin.LinkedInHandler.COMPOSER_EDITORS:
            return LocatorQuery(self.editor)
        if selector == PUBLISH_SELECTOR:
            return LocatorQuery(self.publish)
        return LocatorQuery(self.absent)

    def get_by_role(self, role: str, name: object = None) -> LocatorQuery:
        return LocatorQuery(self.role_trigger)

    async def wait_for_selector(self, selector: str, **kwargs) -> FakeLocator:
        if not self.dialog_open:
            raise TimeoutError(f"no visible selector: {selector}")
        return self.editor

    async def screenshot(self, path: str) -> None:
        self.screenshots.append(path)
        _write_png(path)


class FakeBrowserContext:
    def __init__(self, page: FakePage) -> None:
        self.pages = [page]


class FakeBrowserProvider:
    def __init__(self, page: FakePage) -> None:
        self.page = page

    def __call__(self, browser_data_dir, task_id=None):
        page = self.page

        class _Provider:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self) -> FakeBrowserContext:
                return FakeBrowserContext(page)

            async def __aexit__(self, *exc_info) -> bool:
                return False

        return _Provider()


class StubSettings:
    LINKEDIN_URL = "https://www.linkedin.com/feed/"


def _handler(page: FakePage, monkeypatch, tmp_path) -> linkedin.LinkedInHandler:
    """Build a handler whose browser is ``page`` and whose profile is logged in."""
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "Cookies").write_text("session state")

    async def _noop_delay(*args, **kwargs) -> None:
        return None

    async def _noop_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(linkedin, "get_settings", lambda: StubSettings)
    monkeypatch.setattr(linkedin, "BrowserProvider", FakeBrowserProvider(page))
    monkeypatch.setattr(linkedin.LinkedInHandler, "random_delay", _noop_delay)
    monkeypatch.setattr(platform_base.asyncio, "sleep", _noop_sleep)
    monkeypatch.setattr(platform_base, "EVIDENCE_DIR", tmp_path / "evidence")
    return linkedin.LinkedInHandler(str(profile), task_id="compose")


def _publish_like_clicks(page: FakePage) -> list[str]:
    """Clicked targets that look like a submit/publish control."""
    return [
        click.target()
        for click in page.clicks
        if click is not page.trigger and PUBLISH_TARGET.search(click.target())
    ]


async def test_compose_opens_the_dialog_then_types_the_draft(tmp_path, monkeypatch):
    page = FakePage()
    handler = _handler(page, monkeypatch, tmp_path)

    result = await handler.compose(DRAFT, options={"hold_seconds": 0})

    assert result["status"] == "composed"
    assert result["platform"] == "linkedin"
    assert result["content"] == DRAFT
    assert result["character_count"] == len(DRAFT)
    assert "".join(page.editor.chunks) == DRAFT
    assert result["observed_text"] == DRAFT
    assert page.trigger.clicked
    assert page.editor.clicked
    assert page.clicks.index(page.trigger) < page.clicks.index(page.editor)
    assert _publish_like_clicks(page) == []


async def test_compose_without_trigger_or_editor_raises(tmp_path, monkeypatch):
    page = FakePage(trigger_present=False)
    handler = _handler(page, monkeypatch, tmp_path)

    with pytest.raises(ValueError, match="LinkedIn compose area not found"):
        await handler.compose(DRAFT, options={"hold_seconds": 0})

    assert page.clicks == []
    assert page.editor.chunks == []
