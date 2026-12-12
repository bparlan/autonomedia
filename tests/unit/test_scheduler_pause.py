"""Contract tests for scheduler platform pause handling (INC-07 / M18S1).

The only pause signal left is the ``platforms.is_paused`` row: a paused
platform is never composed, and any other state (no row, ``0``) lets the
platform through. Cooldown-from-history is gone because composing writes no
history.
"""

import json
import sqlite3

import pytest

from autonomedia import scheduler
from autonomedia.core.database import INIT_SCHEMA


class RecordingHandler:
    """Stand-in handler that records (platform, content) compose calls."""

    calls: list[tuple[str, str]] = []

    def __init__(self, browser_data_dir, task_id=None):
        self.browser_data_dir = browser_data_dir
        self.task_id = task_id

    async def compose(self, content, options=None):
        RecordingHandler.calls.append((self.platform, content))
        return {"status": "composed"}


@pytest.fixture
def fake_db(monkeypatch):
    """Isolate the scheduler from the real database with an in-memory one."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(INIT_SCHEMA)
    monkeypatch.setattr(scheduler, "get_pool", lambda: conn)
    yield conn
    conn.close()


@pytest.fixture
def composing(monkeypatch):
    """Register recording handlers and silence the inter-platform sleep."""
    RecordingHandler.calls = []

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(scheduler.asyncio, "sleep", no_sleep)
    for platform in ("mastodon", "linkedin"):
        handler = type(
            f"{platform.title()}RecordingHandler",
            (RecordingHandler,),
            {"platform": platform},
        )
        monkeypatch.setitem(scheduler.HANDLERS, platform, handler)
    return RecordingHandler.calls


def make_idea(**overrides):
    """Build an idea dict shaped like a ``get_ready_ideas`` row."""
    idea = {
        "id": "idea-pause-1",
        "platforms": json.dumps(["mastodon", "linkedin"]),
        "verification_status": json.dumps(
            {"mastodon": {"verified": True}, "linkedin": {"verified": True}}
        ),
        "base_content": "Base content.",
        "link_url": None,
        "metadata": "{}",
    }
    idea.update(overrides)
    return idea


@pytest.mark.parametrize(
    ("is_paused", "expected"),
    [
        pytest.param(None, ["mastodon", "linkedin"], id="no-row"),
        pytest.param(0, ["mastodon", "linkedin"], id="explicitly-unpaused"),
        pytest.param(1, ["linkedin"], id="paused"),
    ],
)
async def test_process_idea_composes_only_unpaused_platforms(
    fake_db, composing, is_paused, expected
):
    """Pause is read from the ``platforms`` row, per platform."""
    if is_paused is not None:
        fake_db.execute(
            "INSERT INTO platforms (name, is_paused) VALUES ('mastodon', ?)",
            (is_paused,),
        )
        fake_db.commit()

    await scheduler.process_idea(make_idea())

    assert [platform for platform, _content in composing] == expected


async def test_paused_platform_handler_is_never_instantiated(
    fake_db, composing, monkeypatch
):
    """A paused platform must be skipped before its handler is constructed."""
    fake_db.execute("INSERT INTO platforms (name, is_paused) VALUES ('mastodon', 1)")
    fake_db.commit()
    instantiated: list[str] = []

    class SpyHandler(RecordingHandler):
        def __init__(self, *args, **kwargs):
            instantiated.append(self.platform)
            super().__init__(*args, **kwargs)

    for platform in ("mastodon", "linkedin"):
        handler = type(
            f"{platform.title()}SpyHandler", (SpyHandler,), {"platform": platform}
        )
        monkeypatch.setitem(scheduler.HANDLERS, platform, handler)

    await scheduler.process_idea(make_idea())

    assert instantiated == ["linkedin"]
