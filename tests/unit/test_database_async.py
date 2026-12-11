"""Contract tests for the async database façade and posting bookkeeping.

The scheduler awaits the ``async_*`` aliases while CLI paths call the sync
originals. These tests pin that both views hit the same SQLite state.
"""

import sqlite3
from collections.abc import Iterator

import pytest

from src.autonomedia.core.database import (
    async_get_ideas_by_status,
    async_init_db,
    async_store_idea,
    close_connection,
    get_idea,
    get_pool,
    mark_posted,
)
from src.autonomedia.core.status import PENDING_REWRITE, POSTED, PUBLISHED


@pytest.fixture
def db(tmp_path, monkeypatch) -> Iterator[sqlite3.Connection]:
    """Point the module connection at a throwaway SQLite file."""
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "test.db"))
    try:
        yield get_pool()
    finally:
        close_connection()


async def test_async_facade_writes_visible_to_sync_reads(db):
    """Awaiting the async store must persist exactly what sync reads see."""
    await async_init_db()

    idea_id = await async_store_idea(
        topic="facade topic",
        base_content="facade content",
        platforms=["mastodon"],
    )

    idea = get_idea(idea_id)
    assert idea is not None
    assert idea["topic"] == "facade topic"
    assert idea["status"] == PENDING_REWRITE


async def test_async_get_ideas_by_status_filters(db):
    """status=None returns every idea; a status value filters the rows."""
    await async_init_db()
    first = await async_store_idea(topic="first", base_content="a", platforms=[])
    second = await async_store_idea(topic="second", base_content="b", platforms=[])

    from src.autonomedia.core.database import update_idea_status

    update_idea_status(second, PUBLISHED)

    everything = await async_get_ideas_by_status(None)
    assert {idea["id"] for idea in everything} == {first, second}

    published = await async_get_ideas_by_status(PUBLISHED)
    assert [idea["id"] for idea in published] == [second]


async def test_mark_posted_persists_status_and_null_url(db):
    """mark_posted tolerates handlers that return no permalink."""
    await async_init_db()
    idea_id = await async_store_idea(
        topic="posted", base_content="c", platforms=["mastodon"]
    )

    mark_posted(idea_id, "mastodon", None)

    idea = get_idea(idea_id)
    assert idea is not None
    assert idea["status"] == POSTED

    row = db.execute(
        "SELECT status, published_url FROM post_history "
        "WHERE idea_id = ? AND platform = ?",
        (idea_id, "mastodon"),
    ).fetchone()
    assert row is not None
    assert row["status"] == POSTED
    assert row["published_url"] is None
