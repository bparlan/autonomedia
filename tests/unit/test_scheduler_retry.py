"""Contract tests for compose cycle isolation and the read-only history API.

The scheduler has no retry/backoff bookkeeping anymore: it makes exactly one
compose attempt per platform, never aborts the cycle when an idea blows up,
and writes no ``post_history`` rows. The history endpoint still reads rows
that were recorded before the publish path was removed.
"""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from autonomedia import scheduler
from autonomedia.ai.rewrites import deterministic_rewrite, rewrite_for_platform
from autonomedia.core.database import (
    close_connection,
    get_idea,
    get_pool,
    get_post_history,
    get_ready_ideas,
    init_db,
    set_verification,
    store_idea,
)
from autonomedia.core.status import FAILED, POSTED
from autonomedia.web.main import app


class _StopCycle(Exception):
    """Sentinel that breaks ``process_ready_ideas`` once a cycle is observed."""


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Run every query against a throwaway database file."""
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "retry.db"))
    init_db()
    try:
        yield get_pool()
    finally:
        close_connection()


@pytest.fixture
def client(db) -> TestClient:
    """HTTP client bound to the throwaway database from ``db``."""
    return TestClient(app)


def _queued_idea(platforms: list[str]) -> str:
    """Store an idea with every platform verified; return its id."""
    idea_id = store_idea("topic", "Base content.", platforms)
    for platform in platforms:
        set_verification(idea_id, platform, True)
    return idea_id


def _queued_row(idea_id: str) -> dict:
    """Return the schedulable row exactly as ``get_ready_ideas`` exposes it."""
    rows = {idea["id"]: idea for idea in get_ready_ideas()}
    return rows[idea_id]


def _idea(idea_id: str, **overrides) -> dict:
    """Build an idea dict shaped like a ``get_ready_ideas`` row."""
    idea = {
        "id": idea_id,
        "platforms": json.dumps(["mastodon"]),
        "verification_status": json.dumps({"mastodon": {"verified": True}}),
        "base_content": "Base content.",
        "link_url": None,
    }
    idea.update(overrides)
    return idea


def _failing_handler(exc: Exception) -> type:
    class Handler:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def compose(self, content: str, options=None):
            raise exc

    return Handler


async def _no_sleep(_seconds: float) -> None:
    return None


async def _run_cycle(monkeypatch, ideas: list[dict], process) -> list[str]:
    """Drive exactly one scheduler cycle and return the processed ids."""

    async def fake_get_ready_ideas():
        return ideas

    async def stop_loop(_seconds: float) -> None:
        raise _StopCycle

    monkeypatch.setattr(scheduler, "get_ready_ideas", fake_get_ready_ideas)
    monkeypatch.setattr(scheduler, "process_idea", process)
    monkeypatch.setattr(scheduler.asyncio, "sleep", stop_loop)
    with pytest.raises(_StopCycle):
        await scheduler.process_ready_ideas()
    return ideas


async def test_one_failing_idea_does_not_abort_the_cycle(monkeypatch):
    """An exception from one idea is isolated; the next idea still runs."""
    calls: list[str] = []

    async def process(idea):
        calls.append(idea["id"])
        if idea["id"] == "idea-1":
            raise RuntimeError("first idea blew up")

    ideas = [_idea("idea-1"), _idea("idea-2")]

    await _run_cycle(monkeypatch, ideas, process)

    assert calls == ["idea-1", "idea-2"]


async def test_compose_failure_is_attempted_once_without_bookkeeping(
    db, monkeypatch
):
    """A failing compose is not retried inline and leaves no history row."""
    idea_id = _queued_idea(["mastodon"])
    before = get_idea(idea_id)

    class CountingHandler:
        calls = 0

        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def compose(self, content: str, options=None):
            CountingHandler.calls += 1
            raise RuntimeError("mastodon broke")

    monkeypatch.setitem(scheduler.HANDLERS, "mastodon", CountingHandler)
    monkeypatch.setattr(scheduler, "_is_platform_paused", lambda _platform: False)
    monkeypatch.setattr(scheduler.asyncio, "sleep", _no_sleep)

    await scheduler.process_idea(_queued_row(idea_id))

    assert CountingHandler.calls == 1
    assert get_post_history(idea_id) == []
    assert get_idea(idea_id) == before


async def test_repeated_compose_never_records_a_history_row(db, monkeypatch):
    """Composing the same idea again stays append-free: status keeps it queued."""
    idea_id = _queued_idea(["mastodon"])
    before = get_idea(idea_id)

    class Handler:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def compose(self, content: str, options=None):
            return {"status": "composed"}

    monkeypatch.setitem(scheduler.HANDLERS, "mastodon", Handler)
    monkeypatch.setattr(scheduler, "_is_platform_paused", lambda _platform: False)
    monkeypatch.setattr(scheduler.asyncio, "sleep", _no_sleep)

    await scheduler.process_idea(_queued_row(idea_id))
    assert idea_id in {idea["id"] for idea in get_ready_ideas()}

    await scheduler.process_idea(_queued_row(idea_id))

    assert get_post_history(idea_id) == []
    assert get_idea(idea_id) == before


def test_posts_endpoint_returns_history_newest_first(client, db):
    """GET /api/ideas/{id}/posts still exposes recorded attempts, newest first."""
    idea_id = _queued_idea(["mastodon"])
    db.execute(
        "INSERT INTO post_history (idea_id, platform, status, published_url) "
        "VALUES (?, 'mastodon', ?, 'https://example.test/ok')",
        (idea_id, POSTED),
    )
    db.execute(
        "INSERT INTO post_history (idea_id, platform, status, error_log) "
        "VALUES (?, 'mastodon', ?, 'later failure')",
        (idea_id, FAILED),
    )
    db.commit()

    response = client.get(f"/api/ideas/{idea_id}/posts")

    assert response.status_code == 200
    body = response.json()
    assert body["idea_id"] == idea_id
    posts = body["posts"]
    assert [post["status"] for post in posts] == [FAILED, POSTED]
    assert posts[0]["error_log"] == "later failure"
    assert posts[1]["published_url"] == "https://example.test/ok"


def test_posts_endpoint_returns_404_for_unknown_idea(client, db):
    """An idea that does not exist yields 404, not an empty history."""
    response = client.get("/api/ideas/missing-idea/posts")

    assert response.status_code == 404


@pytest.mark.parametrize("platform", ["mastodon", "linkedin", "x"])
def test_rewrite_stays_deterministic_when_gemini_key_is_set(
    monkeypatch, caplog, platform
):
    """A configured Gemini key must not switch paths or log a missing module."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-used")
    base_content = "A base post that exercises the deterministic template."
    reference_link = "https://example.test/ref"

    with caplog.at_level(logging.WARNING):
        result = rewrite_for_platform(base_content, platform, reference_link)

    assert result == deterministic_rewrite(base_content, platform, reference_link)
    warnings = [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.WARNING
    ]
    assert not [
        message
        for message in warnings
        if "module" in message.lower() or "gemini" in message.lower()
    ]
