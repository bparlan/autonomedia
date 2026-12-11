"""Contract tests for the posting state model (INC-10).

Readiness is derived per platform from ``post_history``:

* a failed platform stays eligible while the idea stays queued;
* the idea becomes terminal ``posted`` only once every verified platform has
  a successful post-history row;
* cooldown is measured from the latest success (rolling), not from the row's
  creation time.
"""

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from src.autonomedia import scheduler
from src.autonomedia.core.database import (
    close_connection,
    get_idea,
    get_pool,
    get_ready_ideas,
    init_db,
    mark_posted,
    set_verification,
    store_idea,
)
from src.autonomedia.core.status import FAILED, POSTED, PUBLISHED, READY_TO_POST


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
def fast_scheduler(monkeypatch):
    """Patch out inter-platform sleeps and return a handler factory."""
    calls: dict[str, int] = {}

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(scheduler.asyncio, "sleep", no_sleep)

    def handler_for(platform: str, *, fail: bool = False) -> type:
        class Handler:
            def __init__(self, *_args, **_kwargs) -> None:
                pass

            async def post(self, content: str, options=None):
                calls[platform] = calls.get(platform, 0) + 1
                if fail:
                    raise RuntimeError(f"{platform} broke")
                return {"url": f"https://example.test/{platform}"}

        monkeypatch.setitem(scheduler.HANDLERS, platform, Handler)
        return Handler

    return calls, handler_for


def queue_idea(platforms: list[str], cooldown_hours: float = 168) -> str:
    """Store an idea with every platform verified; return its id."""
    idea_id = store_idea("topic", "Base content.", platforms, cooldown_hours)
    for platform in platforms:
        set_verification(idea_id, platform, True)
    return idea_id


def queued_row(idea_id: str) -> dict:
    rows = {idea["id"]: idea for idea in get_ready_ideas()}
    return rows[idea_id]


def post_history(db: sqlite3.Connection, idea_id: str) -> dict[str, dict]:
    rows = db.execute(
        "SELECT platform, status, last_posted_at, published_url "
        "FROM post_history WHERE idea_id = ?",
        (idea_id,),
    ).fetchall()
    return {row["platform"]: dict(row) for row in rows}


async def test_platform_failure_keeps_idea_queued_and_retries_only_it(
    db, fast_scheduler
):
    """A failing platform is retried next cycle; the successful one is not."""
    calls, handler_for = fast_scheduler
    idea_id = queue_idea(["mastodon", "linkedin"])
    handler_for("mastodon")
    handler_for("linkedin", fail=True)

    await scheduler.process_idea(queued_row(idea_id))

    assert calls == {"mastodon": 1, "linkedin": 1}
    idea = get_idea(idea_id)
    assert idea is not None and idea["status"] == READY_TO_POST
    assert idea_id in {idea["id"] for idea in get_ready_ideas()}

    history = post_history(db, idea_id)
    assert history["mastodon"]["status"] == POSTED
    assert history["linkedin"]["status"] == FAILED

    handler_for("mastodon")
    handler_for("linkedin")

    await scheduler.process_idea(queued_row(idea_id))

    assert calls == {"mastodon": 1, "linkedin": 2}
    idea = get_idea(idea_id)
    assert idea is not None and idea["status"] == POSTED
    assert idea_id not in {idea["id"] for idea in get_ready_ideas()}


def test_idea_is_terminal_only_after_every_verified_platform_posts(db):
    """Partial success keeps the idea queued; the last success closes it."""
    idea_id = queue_idea(["mastodon", "linkedin"])

    mark_posted(idea_id, "mastodon", "https://example.test/1")

    idea = get_idea(idea_id)
    assert idea is not None and idea["status"] == READY_TO_POST
    assert idea_id in {row["id"] for row in get_ready_ideas()}

    mark_posted(idea_id, "linkedin", "https://example.test/2")

    idea = get_idea(idea_id)
    assert idea is not None and idea["status"] == POSTED
    assert idea_id not in {row["id"] for row in get_ready_ideas()}


async def test_cooldown_counts_from_latest_success_not_row_creation(
    db, fast_scheduler
):
    """A recent re-post keeps the platform in cooldown even if the row is old."""
    calls, handler_for = fast_scheduler
    idea_id = queue_idea(["mastodon"], cooldown_hours=24)
    handler_for("mastodon")

    now = datetime.now(UTC)
    db.execute(
        "INSERT INTO post_history "
        "(idea_id, platform, status, published_url, created_at, last_posted_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            idea_id,
            "mastodon",
            PUBLISHED,
            "https://example.test/old",
            (now - timedelta(hours=200)).isoformat(),
            (now - timedelta(hours=1)).isoformat(),
        ),
    )
    db.commit()

    await scheduler.process_idea(queued_row(idea_id))

    assert calls == {}


async def test_failure_writes_only_canonical_status_constants(db, fast_scheduler):
    """The failure path records the canonical FAILED constant, never a literal."""
    _, handler_for = fast_scheduler
    idea_id = queue_idea(["mastodon"])
    handler_for("mastodon", fail=True)

    await scheduler.process_idea(queued_row(idea_id))

    history = post_history(db, idea_id)
    assert history["mastodon"]["status"] == FAILED
    assert idea_id in {row["id"] for row in get_ready_ideas()}
