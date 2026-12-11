"""Unit tests for scheduler pause and cooldown handling.

INC-07 contract: the scheduler skips platforms paused in the ``platforms``
table and respects the idea cooldown based on the platform's last posted
timestamp.
"""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from autonomedia import scheduler
from autonomedia.core.database import INIT_SCHEMA


class FakeHandler:
    """Stand-in platform handler that records posted content."""

    instances: list["FakeHandler"] = []

    def __init__(self, browser_data_dir, task_id=None, auth_token=None):
        self.browser_data_dir = browser_data_dir
        self.task_id = task_id
        self.auth_token = auth_token
        self.posts: list[str] = []
        FakeHandler.instances.append(self)

    async def post(self, content, options=None):
        self.posts.append(content)
        return {"url": f"https://example.test/{len(FakeHandler.instances)}"}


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
def fake_posting(monkeypatch):
    """Replace DB writes, handler registry, and inter-platform sleep."""
    posted: list[tuple[str, str, str]] = []

    async def fake_record_post(idea_id, platform, success, error=None, url=None):
        if success:
            posted.append((idea_id, platform, url))
        return 0

    async def no_sleep(_seconds):
        return None

    FakeHandler.instances.clear()
    monkeypatch.setitem(scheduler.HANDLERS, "mastodon", FakeHandler)
    monkeypatch.setitem(scheduler.HANDLERS, "linkedin", FakeHandler)
    monkeypatch.setattr(scheduler, "record_post", fake_record_post)
    monkeypatch.setattr(scheduler.asyncio, "sleep", no_sleep)
    return posted


def make_idea(**overrides):
    """Build an idea dict shaped like a ``get_ready_ideas`` row."""
    idea = {
        "id": "idea-pause-1",
        "platforms": json.dumps(["mastodon"]),
        "verification_status": json.dumps({"mastodon": {"verified": True}}),
        "cooldown_hours": 168,
        "base_content": "Base content.",
        "link_url": None,
        "metadata": "{}",
    }
    idea.update(overrides)
    return idea


def add_post_history(conn, idea_id, platform, created_at):
    conn.execute(
        """
        INSERT INTO post_history (idea_id, platform, status, created_at)
        VALUES (?, ?, 'posted', ?)
        """,
        (idea_id, platform, created_at.isoformat()),
    )
    conn.commit()


async def test_paused_platform_is_skipped(fake_db, fake_posting):
    """A paused platform receives no post; other verified platforms still do."""
    posted = fake_posting
    fake_db.execute(
        "INSERT INTO platforms (name, is_paused) VALUES ('mastodon', 1)"
    )
    fake_db.commit()

    await scheduler.process_idea(
        make_idea(
            platforms=json.dumps(["mastodon", "linkedin"]),
            verification_status=json.dumps(
                {"mastodon": {"verified": True}, "linkedin": {"verified": True}}
            ),
        )
    )

    assert [handler.posts for handler in FakeHandler.instances] == [
        ["Base content."]
    ]
    assert posted == [
        ("idea-pause-1", "linkedin", "https://example.test/1")
    ]


async def test_recent_post_keeps_platform_in_cooldown(fake_db, fake_posting):
    """A platform posted to within the cooldown window is skipped."""
    posted = fake_posting
    add_post_history(
        fake_db,
        "idea-pause-1",
        "mastodon",
        datetime.now(UTC) - timedelta(hours=1),
    )

    await scheduler.process_idea(make_idea())

    assert FakeHandler.instances == []
    assert posted == []


async def test_post_after_cooldown_window(fake_db, fake_posting):
    """A platform whose last post is older than the cooldown posts again."""
    posted = fake_posting
    add_post_history(
        fake_db,
        "idea-pause-1",
        "mastodon",
        datetime.now(UTC) - timedelta(hours=200),
    )

    await scheduler.process_idea(make_idea(cooldown_hours=168))

    assert [handler.posts for handler in FakeHandler.instances] == [
        ["Base content."]
    ]
    assert posted == [
        ("idea-pause-1", "mastodon", "https://example.test/1")
    ]
