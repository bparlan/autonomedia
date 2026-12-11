"""End-to-end integration: real SQLite file, real scheduler, no network.

The scheduler is driven with a fake platform handler registry, so the suite
exercises the shipped storage and posting path (store -> approve -> post ->
post_history) against a throwaway database instead of mocking the façade.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from autonomedia import scheduler
from autonomedia.core import database
from autonomedia.core.status import FAILED, POSTED, READY_TO_POST


class RecordingHandler:
    """Platform handler double that records content and can be told to fail."""

    posts: list[str] = []
    failures_left = 0

    def __init__(self, browser_data_dir, task_id=None, auth_token=None) -> None:
        self.browser_data_dir = browser_data_dir
        self.task_id = task_id
        self.auth_token = auth_token

    async def post(self, content, options=None):
        RecordingHandler.posts.append(content)
        if RecordingHandler.failures_left:
            RecordingHandler.failures_left -= 1
            raise ConnectionError("platform unavailable")
        return {"url": "https://example.test/post/1"}


@pytest.fixture
def sqlite_db(tmp_path, monkeypatch) -> Iterator[None]:
    """Point the façade at a fresh file database and reset the connection."""
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "integration.db"))
    database.close_connection()
    database.init_db()
    yield
    database.close_connection()


@pytest.fixture
def fake_platform(monkeypatch, sqlite_db) -> None:
    """Route scheduler posting through the recording handler, no real sleeps."""
    RecordingHandler.posts.clear()
    RecordingHandler.failures_left = 0
    monkeypatch.setitem(scheduler.HANDLERS, "mastodon", RecordingHandler)
    monkeypatch.setattr(scheduler.asyncio, "sleep", _no_sleep)


async def _no_sleep(_seconds: float) -> None:
    return None


async def _store_approved_idea() -> str:
    idea_id = database.store_idea(
        "Integration topic", "Base content for integration.", ["mastodon"]
    )
    updated = database.approve_idea(idea_id, "mastodon")
    assert updated is not None and updated["status"] == READY_TO_POST
    return idea_id


async def test_idea_round_trip_posts_and_closes(fake_platform) -> None:
    idea_id = await _store_approved_idea()

    ideas = database.get_ready_ideas()
    assert [idea["id"] for idea in ideas] == [idea_id]
    await scheduler.process_idea(ideas[0])

    assert RecordingHandler.posts == ["Base content for integration."]
    idea = database.get_idea(idea_id)
    assert idea is not None and idea["status"] == POSTED

    history = database.get_post_history(idea_id)
    assert len(history) == 1
    assert history[0]["platform"] == "mastodon"
    assert history[0]["status"] == POSTED
    assert history[0]["published_url"] == "https://example.test/post/1"


async def test_cooldown_skips_existing_post_on_next_cycle(
    fake_platform, monkeypatch
) -> None:
    idea_id = database.store_idea(
        "Integration topic", "Base content for integration.", ["mastodon", "linkedin"]
    )
    database.approve_idea(idea_id, "mastodon")
    updated = database.approve_idea(idea_id, "linkedin")
    assert updated is not None

    # No handler for the second platform, so the idea stays ready_to_post after
    # the mastodon success; the next cycle must skip mastodon as in cooldown.
    monkeypatch.delitem(scheduler.HANDLERS, "linkedin", raising=False)
    await scheduler.process_idea(database.get_ready_ideas()[0])
    await scheduler.process_idea(database.get_ready_ideas()[0])

    assert len(RecordingHandler.posts) == 1
    history = database.get_post_history(idea_id)
    assert [row["platform"] for row in history] == ["mastodon"]


async def test_failures_back_off_then_end_terminally(fake_platform) -> None:
    RecordingHandler.failures_left = database.MAX_ATTEMPTS
    idea_id = await _store_approved_idea()

    await scheduler.process_idea(database.get_ready_ideas()[0])

    failed = database.get_idea(idea_id)
    assert failed is not None and failed["attempt_count"] == 1
    assert scheduler._is_in_backoff(failed) is True

    for _ in range(database.MAX_ATTEMPTS - 1):
        await scheduler.process_idea(database.get_ready_ideas()[0])

    terminal = database.get_idea(idea_id)
    assert terminal is not None and terminal["status"] == FAILED
    history = database.get_post_history(idea_id)
    assert [row["status"] for row in history] == [FAILED] * database.MAX_ATTEMPTS
    assert database.get_ready_ideas() == []
