"""Contract tests for the INC-15 retry/failure surface.

Every assertion below defends a behavior that can regress independently:

* the scheduler honours exponential backoff before attempting a failed idea;
* the third failed attempt is terminal and keeps its error in ``post_history``;
* one failing idea cannot abort the rest of a scheduler cycle;
* a successful attempt appends exactly one history row (scheduler and manual);
* ``GET /api/ideas/{id}/posts`` exposes that history newest-first;
* rewrites stay deterministic when ``GEMINI_API_KEY`` is configured.
"""

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from autonomedia import run_manual, scheduler
from autonomedia.ai.rewrites import deterministic_rewrite, rewrite_for_platform
from autonomedia.core.database import (
    MAX_ATTEMPTS,
    close_connection,
    get_idea,
    get_pool,
    get_post_history,
    get_ready_ideas,
    init_db,
    record_post,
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
        "cooldown_hours": 168,
        "base_content": "Base content.",
        "link_url": None,
        "attempt_count": 0,
        "last_attempt_at": None,
    }
    idea.update(overrides)
    return idea


def _failing_handler(exc: Exception) -> type:
    class Handler:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def post(self, content: str, options=None):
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


@pytest.mark.parametrize(
    ("attempts", "age_seconds", "expected"),
    [
        # First retry waits 60s; second retry waits 120s (not another 60s).
        (1, 30, True),
        (1, 90, False),
        (2, 90, True),
        (2, 150, False),
        # A never-attempted idea is never in backoff.
        (0, 30, False),
    ],
)
def test_is_in_backoff_uses_exponential_threshold(attempts, age_seconds, expected):
    """attempt N waits 60 * 2**(N-1) seconds before the next attempt."""
    idea = {
        "attempt_count": attempts,
        "last_attempt_at": (
            datetime.now(UTC) - timedelta(seconds=age_seconds)
        ).isoformat(),
    }

    assert scheduler._is_in_backoff(idea) is expected


@pytest.mark.parametrize(
    ("attempts", "age_seconds", "invoked"),
    [
        (1, 30, False),
        (2, 90, False),
        (2, 150, True),
    ],
)
async def test_process_ready_ideas_skips_idea_until_backoff_elapses(
    monkeypatch, attempts, age_seconds, invoked
):
    """The loop never calls process_idea while an idea is in backoff."""
    calls: list[str] = []

    async def process(idea):
        calls.append(idea["id"])

    last_attempt = (datetime.now(UTC) - timedelta(seconds=age_seconds)).isoformat()
    ideas = [
        _idea("idea-backoff", attempt_count=attempts, last_attempt_at=last_attempt)
    ]

    await _run_cycle(monkeypatch, ideas, process)

    assert calls == (["idea-backoff"] if invoked else [])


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


async def test_third_failure_is_terminal_and_keeps_error(db, monkeypatch):
    """At MAX_ATTEMPTS the idea turns FAILED, leaves the queue, keeps the error."""
    idea_id = _queued_idea(["mastodon"])
    record_post(idea_id, "mastodon", False, error="first failure")
    record_post(idea_id, "mastodon", False, error="second failure")

    row = get_idea(idea_id)
    assert row is not None
    assert row["attempt_count"] == MAX_ATTEMPTS - 1
    assert idea_id in {idea["id"] for idea in get_ready_ideas()}

    monkeypatch.setitem(
        scheduler.HANDLERS,
        "mastodon",
        _failing_handler(RuntimeError("mastodon broke")),
    )
    monkeypatch.setattr(scheduler.asyncio, "sleep", _no_sleep)

    await scheduler.process_idea(_queued_row(idea_id))

    row = get_idea(idea_id)
    assert row is not None
    assert row["status"] == FAILED
    assert row["attempt_count"] == MAX_ATTEMPTS
    assert idea_id not in {idea["id"] for idea in get_ready_ideas()}

    latest = get_post_history(idea_id)[0]
    assert latest["status"] == FAILED
    assert latest["error_log"] == "mastodon broke"


async def test_scheduler_success_appends_exactly_one_history_row(db, monkeypatch):
    """A successful attempt is recorded once, not once per mark_posted call."""
    idea_id = _queued_idea(["mastodon"])

    class Handler:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def post(self, content: str, options=None):
            return {"url": "https://example.test/ok"}

    monkeypatch.setitem(scheduler.HANDLERS, "mastodon", Handler)
    monkeypatch.setattr(scheduler.asyncio, "sleep", _no_sleep)

    await scheduler.process_idea(_queued_row(idea_id))

    rows = get_post_history(idea_id)
    assert len(rows) == 1
    assert rows[0]["status"] == POSTED
    assert rows[0]["published_url"] == "https://example.test/ok"
    assert get_idea(idea_id)["status"] == POSTED


async def test_manual_success_appends_one_row_and_stores_null_url(db, monkeypatch):
    """run_one_shot records one row; a missing url is stored as NULL."""
    idea_id = _queued_idea(["mastodon"])

    class Handler:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def post(self, content: str, options=None):
            return {"success": True}

    class FakeSettings:
        def profile_dir(self, platform: str) -> str:
            return f"/tmp/{platform}"

        def auth_token(self, platform: str) -> None:
            return None

    monkeypatch.setattr(run_manual, "MastodonHandler", Handler)
    monkeypatch.setattr(run_manual, "settings", FakeSettings())

    await run_manual.run_one_shot(idea_id, ["mastodon"])

    rows = get_post_history(idea_id)
    assert len(rows) == 1
    assert rows[0]["status"] == POSTED
    assert rows[0]["published_url"] is None


def test_posts_endpoint_returns_attempts_newest_first(client, db):
    """GET /api/ideas/{id}/posts exposes every attempt, newest first."""
    idea_id = _queued_idea(["mastodon"])
    record_post(idea_id, "mastodon", True, url="https://example.test/ok")
    record_post(idea_id, "mastodon", False, error="later failure")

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
