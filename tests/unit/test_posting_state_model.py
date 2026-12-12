"""Contract tests for the compose-only state invariant (M18S1).

Composing publishes nothing, so ``process_idea`` must leave the idea row and
``post_history`` exactly as they were — on success and on failure. An idea
that was schedulable before a compose attempt stays schedulable after it.
"""

import pytest

from autonomedia import scheduler
from autonomedia.core.database import (
    close_connection,
    get_idea,
    get_pool,
    get_ready_ideas,
    init_db,
    set_verification,
    store_idea,
)


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Run every query against a throwaway database file."""
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "state.db"))
    init_db()
    try:
        yield get_pool()
    finally:
        close_connection()


@pytest.fixture
def compose_calls(monkeypatch):
    """Patch pause lookup and sleep; return the recorded compose calls."""
    calls: list[tuple[str, str]] = []

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(scheduler, "_is_platform_paused", lambda _platform: False)
    monkeypatch.setattr(scheduler.asyncio, "sleep", no_sleep)

    def register(platform: str, *, error: Exception | None = None) -> None:
        class Handler:
            def __init__(self, *_args, **_kwargs) -> None:
                pass

            async def compose(self, content: str, options=None):
                calls.append((platform, content))
                if error is not None:
                    raise error
                return {"status": "composed"}

        monkeypatch.setitem(scheduler.HANDLERS, platform, Handler)

    return calls, register


def queue_idea(platforms: list[str]) -> str:
    """Store an idea with every platform verified; return its id."""
    idea_id = store_idea("topic", "Base content.", platforms)
    for platform in platforms:
        set_verification(idea_id, platform, True)
    return idea_id


def queued_row(idea_id: str) -> dict:
    """Return the schedulable row exactly as ``get_ready_ideas`` exposes it."""
    rows = {idea["id"]: idea for idea in get_ready_ideas()}
    return rows[idea_id]


def post_history_rows(db) -> list[dict]:
    return [
        dict(row)
        for row in db.execute("SELECT * FROM post_history").fetchall()
    ]


async def test_compose_leaves_idea_and_history_untouched(db, compose_calls):
    """Successful compose mutates nothing: no history row, same idea row."""
    calls, register = compose_calls
    idea_id = queue_idea(["mastodon", "linkedin"])
    register("mastodon")
    register("linkedin")
    before = get_idea(idea_id)

    await scheduler.process_idea(queued_row(idea_id))

    assert dict(calls) == {
        "mastodon": "Base content.",
        "linkedin": "Base content.",
    }
    assert post_history_rows(db) == []
    assert get_idea(idea_id) == before
    assert idea_id in {idea["id"] for idea in get_ready_ideas()}


async def test_failed_compose_leaves_idea_and_history_untouched(db, compose_calls):
    """A failing compose is not a posted dispatch: state and history stay put."""
    calls, register = compose_calls
    idea_id = queue_idea(["mastodon", "linkedin"])
    register("mastodon")
    register("linkedin", error=RuntimeError("linkedin broke"))
    before = get_idea(idea_id)

    await scheduler.process_idea(queued_row(idea_id))

    assert [platform for platform, _content in calls] == ["mastodon", "linkedin"]
    assert post_history_rows(db) == []
    assert get_idea(idea_id) == before
    assert idea_id in {idea["id"] for idea in get_ready_ideas()}
