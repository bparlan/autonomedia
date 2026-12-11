"""Unit tests for scheduler posting behavior.

INC-05 contract: the scheduler posts an idea's ``base_content`` verbatim and
never generates platform rewrites.
"""

import json

import pytest

from src.autonomedia import scheduler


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
def fake_posting(monkeypatch):
    """Replace DB writes, handler registry, and inter-platform sleep."""
    posted: list[tuple[str, str, str]] = []
    statuses: list[tuple[str, str, dict | None]] = []

    async def fake_mark_posted(idea_id, platform, url):
        posted.append((idea_id, platform, url))

    async def fake_update_status(idea_id, status, verification_status=None):
        statuses.append((idea_id, status, verification_status))

    async def no_sleep(_seconds):
        return None

    FakeHandler.instances.clear()
    monkeypatch.setitem(scheduler.HANDLERS, "mastodon", FakeHandler)
    monkeypatch.setattr(scheduler, "mark_posted", fake_mark_posted)
    monkeypatch.setattr(scheduler, "update_idea_status", fake_update_status)
    monkeypatch.setattr(scheduler.asyncio, "sleep", no_sleep)
    return posted, statuses


def make_idea(**overrides):
    """Build an idea dict shaped like a ``get_ready_ideas`` row."""
    idea = {
        "id": "idea-1",
        "platforms": json.dumps(["mastodon"]),
        "verification_status": json.dumps({"mastodon": {"verified": True}}),
        "cooldown_hours": 168,
        "base_content": "Original base content.",
        "link_url": None,
        "metadata": {},
    }
    idea.update(overrides)
    return idea


async def test_process_idea_posts_base_content_verbatim(fake_posting, monkeypatch):
    """The handler must receive base_content unchanged; no rewrite call."""
    posted, _ = fake_posting
    content = "Original base content, verbatim.\nSecond line ends with a period."
    calls = []

    def boom(*args, **kwargs):
        calls.append(args)
        raise AssertionError("rewrite_for_platform must not be called")

    monkeypatch.setattr(scheduler, "rewrite_for_platform", boom, raising=False)

    await scheduler.process_idea(make_idea(base_content=content))

    assert calls == []
    assert len(FakeHandler.instances) == 1
    assert FakeHandler.instances[0].posts == [content]
    assert posted == [("idea-1", "mastodon", "https://example.test/1")]


async def test_process_idea_posts_same_base_content_to_each_verified_platform(
    fake_posting, monkeypatch
):
    """Every verified platform receives the same base_content, unmodified."""
    _, _ = fake_posting
    content = "Shared base content for all platforms."
    monkeypatch.setitem(scheduler.HANDLERS, "linkedin", FakeHandler)

    await scheduler.process_idea(
        make_idea(
            platforms=json.dumps(["mastodon", "linkedin"]),
            verification_status=json.dumps(
                {"mastodon": {"verified": True}, "linkedin": {"verified": True}}
            ),
            base_content=content,
        )
    )

    assert [handler.posts for handler in FakeHandler.instances] == [
        [content],
        [content],
    ]


async def test_process_idea_skips_unverified_platform(fake_posting):
    """No post is attempted when the platform is not verified."""
    posted, statuses = fake_posting

    await scheduler.process_idea(
        make_idea(
            verification_status=json.dumps({"mastodon": {"verified": False}}),
        )
    )

    assert FakeHandler.instances == []
    assert posted == []
    assert statuses == []
