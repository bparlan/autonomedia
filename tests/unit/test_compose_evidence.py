"""Compose evidence contract: the composer gets the stored draft verbatim.

Two user-visible promises are pinned here:

* every handler types exactly the stored draft (no formatter or normalizer
  second-guessing it on the way to the composer), and
* the read-back evidence distinguishes harmless whitespace reflow from a
  genuinely different draft, and screenshot failures never lose the compose.

The browser is replaced by recording doubles; nothing opens a socket and the
screenshot writes to ``tmp_path``.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from autonomedia.core.platform import base as platform_base

PLATFORMS = ("mastodon", "linkedin", "x")

# Each draft is one the platform formatters used to rewrite: a hashtag the old
# Mastodon path duplicated, a first line the X hook joiner collapsed, and
# repeated/trailing whitespace ``normalize_content`` used to flatten.
DRAFTS = (
    "Launch thoughts #Build",
    "Hook line\nsecond line",
    "Hook\n\nBody #Build",
    "Final sentence!  ",
)

HANDLER_CLASSES = {
    "mastodon": "MastodonHandler",
    "linkedin": "LinkedInHandler",
    "x": "XHandler",
}


def _write_png(path: str) -> None:
    Path(path).write_bytes(b"png")


def _png_exists(path: str) -> bool:
    return Path(path).exists()


class RecordingLocator:
    """Composer double: records typed chunks and reads back what it holds."""

    def __init__(self) -> None:
        self.chunks: list[str] = []

    async def press_sequentially(self, chunk: str, delay: float) -> None:
        self.chunks.append(chunk)

    async def inner_text(self) -> str:
        return "".join(self.chunks)

    async def wait_for(self, **kwargs) -> None:
        return None

    async def is_visible(self) -> bool:
        return True

    async def count(self) -> int:
        return 1

    async def click(self) -> None:
        """Focusing an already-open composer is the only click compose makes."""
        return None


class ComposerQuery:
    """Playwright locator-query double with exactly one match."""

    def __init__(self, locator: RecordingLocator) -> None:
        self.first = locator

    async def count(self) -> int:
        return 1


class FakePage:
    """Composer page double: navigation, a composer query, a screenshot."""

    def __init__(self, locator: RecordingLocator) -> None:
        self.locator_double = locator
        self.screenshots: list[str] = []

    async def goto(self, url: str) -> None:
        self.url = url

    def get_by_placeholder(self, placeholder: str) -> ComposerQuery:
        return ComposerQuery(self.locator_double)

    def locator(self, selector: str) -> ComposerQuery:
        return ComposerQuery(self.locator_double)

    async def screenshot(self, path: str) -> None:
        self.screenshots.append(path)
        _write_png(path)

    def get_by_role(self, *args, **kwargs):
        raise AssertionError("compose must not resolve a role control")

    def click(self, *args, **kwargs):
        raise AssertionError("compose must not click")


class FakeBrowserContext:
    def __init__(self, page: FakePage) -> None:
        self.pages = [page]


def _provider(context: FakeBrowserContext):
    class FakeBrowserProvider:
        def __init__(self, browser_data_dir, task_id=None):
            self.browser_data_dir = browser_data_dir
            self.task_id = task_id

        async def __aenter__(self):
            return context

        async def __aexit__(self, *exc_info):
            return False

    return FakeBrowserProvider


@pytest.fixture
def instant(monkeypatch):
    """No RNG waits, no hold, evidence under ``tmp_path``."""

    async def _sleep(_seconds: float) -> None:
        return None

    async def _delay(*args, **kwargs) -> None:
        return None

    monkeypatch.setattr(platform_base.asyncio, "sleep", _sleep)
    monkeypatch.setattr(platform_base.PlatformHandler, "random_delay", _delay)
    monkeypatch.setenv("COMPOSE_HOLD_SECONDS", "0")


def _handler(platform: str, profile: Path):
    module = importlib.import_module(f"autonomedia.platforms.{platform}.task_handler")
    handler_class = getattr(module, HANDLER_CLASSES[platform])
    return module, handler_class(str(profile), task_id="evidence")


@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("draft", DRAFTS)
async def test_handler_types_the_stored_draft_byte_for_byte(
    platform, draft, tmp_path, monkeypatch, instant
):
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "Cookies").write_text("session state")
    evidence_dir = tmp_path / "evidence"
    monkeypatch.setattr(platform_base, "EVIDENCE_DIR", evidence_dir)

    locator = RecordingLocator()
    page = FakePage(locator)
    module, handler = _handler(platform, profile)
    monkeypatch.setattr(module, "BrowserProvider", _provider(FakeBrowserContext(page)))

    result = await handler.compose(draft, options={})

    assert "".join(locator.chunks) == draft
    assert result["status"] == "composed"
    assert result["content"] == draft
    assert result["platform"] == platform
    assert result["character_count"] == len(draft)
    assert result["observed_text"] == draft
    assert result["text_matches"] is True
    assert Path(result["evidence_path"]).parent == evidence_dir
    assert page.screenshots == [result["evidence_path"]]
    assert _png_exists(result["evidence_path"])


class ReadingLocator:
    """Read-back double returning whatever the composer holds."""

    def __init__(self, text: str):
        self.text = text

    async def inner_text(self) -> str:
        return self.text


class FallbackLocator:
    """Editable-content double: ``inner_text`` fails, ``input_value`` works."""

    def __init__(self, text: str) -> None:
        self.text = text

    async def inner_text(self) -> str:
        raise RuntimeError("contenteditable is empty")

    async def input_value(self) -> str:
        return self.text


class TextAreaLocator:
    """Textarea double: no ``inner_text``, only ``input_value``."""

    def __init__(self, text: str) -> None:
        self.text = text

    async def input_value(self) -> str:
        return self.text


class ScreenshotPage:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.attempts: list[str] = []

    async def screenshot(self, path: str) -> None:
        self.attempts.append(path)
        if self.error is not None:
            raise self.error
        _write_png(path)


@pytest.mark.parametrize(
    ("stored", "observed"),
    [
        ("line one\nline two", "line one\n\nline two"),
        ("one two", "one   two"),
        ("trailing space ", "trailing space"),
    ],
)
async def test_text_matches_ignores_whitespace_reflow(
    stored, observed, tmp_path, monkeypatch, instant
):
    monkeypatch.setattr(platform_base, "EVIDENCE_DIR", tmp_path / "evidence")
    _module, handler = _handler("mastodon", tmp_path / "profile")

    result = await handler.capture_compose_evidence(
        ReadingLocator(observed), ScreenshotPage(), text=stored, options={}
    )

    assert result["observed_text"] == observed
    assert result["text_matches"] is True
    assert result["evidence_path"] is not None


@pytest.mark.parametrize(
    ("stored", "observed"),
    [
        ("one two three", "one three"),
        ("one two", "one two three"),
        ("one two", "one tw0"),
    ],
)
async def test_text_matches_flags_a_genuinely_different_draft(
    stored, observed, tmp_path, monkeypatch, instant
):
    monkeypatch.setattr(platform_base, "EVIDENCE_DIR", tmp_path / "evidence")
    _module, handler = _handler("mastodon", tmp_path / "profile")

    result = await handler.capture_compose_evidence(
        ReadingLocator(observed), ScreenshotPage(), text=stored, options={}
    )

    assert result["observed_text"] == observed
    assert result["text_matches"] is False


@pytest.mark.parametrize(
    "locator",
    [
        FallbackLocator("body"),
        TextAreaLocator("body"),
    ],
)
async def test_read_back_falls_back_to_input_value(
    locator, tmp_path, monkeypatch, instant
):
    monkeypatch.setattr(platform_base, "EVIDENCE_DIR", tmp_path / "evidence")
    _module, handler = _handler("mastodon", tmp_path / "profile")

    result = await handler.capture_compose_evidence(
        locator, ScreenshotPage(), text="body", options={}
    )

    assert result["observed_text"] == "body"
    assert result["text_matches"] is True


async def test_screenshot_failure_keeps_the_observation_without_a_path(
    tmp_path, monkeypatch, instant
):
    monkeypatch.setattr(platform_base, "EVIDENCE_DIR", tmp_path / "evidence")
    _module, handler = _handler("mastodon", tmp_path / "profile")

    page = ScreenshotPage(error=RuntimeError("disk full"))
    result = await handler.capture_compose_evidence(
        ReadingLocator("body"),
        page,
        text="body",
        options={},
    )

    assert len(page.attempts) == 1
    assert result["observed_text"] == "body"
    assert result["text_matches"] is True
    assert result["evidence_path"] is None


def test_explicit_hold_option_beats_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPOSE_HOLD_SECONDS", "30")
    _module, handler = _handler("mastodon", tmp_path / "profile")

    assert handler.hold_seconds({"hold_seconds": 0}) == 0


def test_environment_hold_applies_without_an_option(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPOSE_HOLD_SECONDS", "12.5")
    _module, handler = _handler("mastodon", tmp_path / "profile")

    assert handler.hold_seconds({}) == 12.5
