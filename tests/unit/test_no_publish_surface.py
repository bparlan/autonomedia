"""Guard the platform layer: composition only, no publish surface (M18S1).

The runtime types drafts into a composer and stops. These tests fail if a
submit click, a submit selector, or a publishing method comes back, and they
pin the offline profile checks that decide whether composing may start.
"""

import ast
import importlib
import re
from pathlib import Path

import pytest

from autonomedia.core.platform.base import (
    PlatformHandler,
    PostingDisabled,
    ProfileMissing,
)

ROOT = Path(__file__).resolve().parents[2]
PLATFORM_SOURCES = sorted(
    path
    for path in (ROOT / "src" / "autonomedia" / "platforms").rglob("*.py")
    if "__pycache__" not in path.parts
)
PLATFORM_SOURCE_IDS = [path.relative_to(ROOT).as_posix() for path in PLATFORM_SOURCES]

# Substrings that only belong to a submit control. Anything matching one of
# these lives in the publish path this milestone deleted.
SUBMIT_SELECTOR_PATTERNS = (
    # Bluesky's submit (data-testid / aria-label); it belongs in publish.py.
    re.compile(r"composerPublishBtn|Publish post", re.IGNORECASE),
    re.compile(r"\[type\s*=\s*[\"']?submit", re.IGNORECASE),
    re.compile(r"\.btn-primary", re.IGNORECASE),
    re.compile(
        r"//button\[contains\([^)]*[\"'](?:Post|Toot|Share)[\"']",
        re.IGNORECASE,
    ),
    re.compile(
        r"get_by_role\(\s*[\"']button[\"']\s*,\s*name\s*=\s*"
        r"[\"'](?:Post|Toot|Share)",
        re.IGNORECASE,
    ),
)

HANDLER_MODULES = (
    ("autonomedia.platforms.mastodon.task_handler", "MastodonHandler"),
    ("autonomedia.platforms.linkedin.task_handler", "LinkedInHandler"),
    ("autonomedia.platforms.x.task_handler", "XHandler"),
    ("autonomedia.platforms.bluesky.task_handler", "BlueskyHandler"),
    ("autonomedia.platforms.threads.task_handler", "ThreadsHandler"),
    ("autonomedia.platforms.facebook_pages.task_handler", "FacebookPagesHandler"),
)
HANDLER_IDS = [
    module_name.rsplit(".", 1)[0].rsplit(".", 1)[-1]
    for module_name, _class_name in HANDLER_MODULES
]


# Receivers that may receive a click: keyboard focus into an already-open
# composer, plus the control that opens it. Any other receiver - in particular
# a submit control - fails the guard.
CLICK_RECEIVERS = {
    "src/autonomedia/platforms/linkedin/task_handler.py": {"trigger", "editor"},
    # Bluesky's composer is a dialog behind a "New post" button.
    "src/autonomedia/platforms/bluesky/task_handler.py": {"trigger"},
    # Threads opens a "New thread" dialog; a Facebook Page opens its post
    # dialog from "What's on your mind?". Openers only, never a submit.
    "src/autonomedia/platforms/threads/task_handler.py": {"trigger"},
    "src/autonomedia/platforms/facebook_pages/task_handler.py": {"trigger"},
}


def _click_receivers(tree: ast.AST) -> list[str]:
    receivers = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr.startswith("click"):
            value = node.func.value
            receivers.append(value.id if isinstance(value, ast.Name) else "<expr>")
    return receivers


@pytest.mark.parametrize("source", PLATFORM_SOURCES, ids=PLATFORM_SOURCE_IDS)
def test_platform_module_clicks_only_composer_entry_points(source):
    """Composing may enter/focus a composer; it never clicks a submit control."""
    relative = source.relative_to(ROOT).as_posix()
    allowed = CLICK_RECEIVERS.get(relative, set())
    unexpected = [
        name
        for name in _click_receivers(ast.parse(source.read_text()))
        if name not in allowed
    ]

    assert unexpected == []


@pytest.mark.parametrize("source", PLATFORM_SOURCES, ids=PLATFORM_SOURCE_IDS)
def test_platform_module_has_no_submit_selectors(source):
    text = source.read_text()
    hits = [
        (pattern.pattern, match.group(0))
        for pattern in SUBMIT_SELECTOR_PATTERNS
        for match in (pattern.search(text),)
        if match
    ]

    assert hits == []


def test_posting_disabled_keeps_its_publish_free_meaning():
    """The marker survives as an exception type callers can catch."""
    assert issubclass(PostingDisabled, RuntimeError)


def test_compose_is_the_abstract_platform_contract():
    assert "compose" in PlatformHandler.__abstractmethods__


@pytest.mark.parametrize(
    ("module_name", "class_name"), HANDLER_MODULES, ids=HANDLER_IDS
)
async def test_validate_auth_is_offline_profile_state(
    module_name, class_name, tmp_path
):
    """Auth means local profile evidence: missing -> False, any file -> True."""
    handler_class = getattr(importlib.import_module(module_name), class_name)
    profile = tmp_path / "profile"
    handler = handler_class(str(profile), task_id="test")

    assert await handler.validate_auth() is False

    profile.mkdir()
    assert await handler.validate_auth() is False

    (profile / "Cookies").write_text("session state")
    assert await handler.validate_auth() is True


@pytest.mark.parametrize(
    ("module_name", "class_name"), HANDLER_MODULES, ids=HANDLER_IDS
)
async def test_compose_refuses_a_missing_profile_before_any_browser(
    module_name, class_name, tmp_path, monkeypatch
):
    """No profile: ProfileMissing, and the browser provider is never entered."""
    module = importlib.import_module(module_name)

    class ExplodingBrowserProvider:
        def __init__(self, *args, **kwargs):
            raise AssertionError("browser launched without a profile")

        async def __aenter__(self):
            raise AssertionError("browser launched without a profile")

        async def __aexit__(self, *exc_info):
            return False

    monkeypatch.setattr(module, "BrowserProvider", ExplodingBrowserProvider)

    handler = getattr(module, class_name)(str(tmp_path / "missing"), task_id="test")

    with pytest.raises(ProfileMissing):
        await handler.compose("A draft", options={})
