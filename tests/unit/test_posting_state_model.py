"""Contract tests for the compose-only state model (M18S1).

Composing publishes nothing, so the idea state machine lives entirely in
``record_post``: success closes the idea only once every verified platform has
a success row, failures accumulate and become terminal at ``MAX_ATTEMPTS``,
and a later success resets the consecutive-failure counter.
"""

from __future__ import annotations

import pytest

from autonomedia.core.database import (
    MAX_ATTEMPTS,
    approve_idea,
    close_connection,
    get_idea,
    get_pool,
    get_post_history,
    get_ready_ideas,
    init_db,
    record_post,
    store_idea,
)
from autonomedia.core.status import FAILED, POSTED, READY_TO_POST


@pytest.fixture
def db(tmp_path, monkeypatch):
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "state.db"))
    init_db()
    try:
        yield get_pool()
    finally:
        close_connection()


def _queued_idea(platforms: list[str]) -> dict:
    idea_id = store_idea("topic", "Base content", platforms)
    for platform in platforms:
        approve_idea(idea_id, platform)
    return get_idea(idea_id)


def test_success_closes_the_idea_only_after_every_verified_platform_posts(db):
    idea = _queued_idea(["mastodon", "linkedin"])
    assert idea["status"] == READY_TO_POST

    assert record_post(idea["id"], "mastodon", True) == 0
    assert get_idea(idea["id"])["status"] == READY_TO_POST

    assert record_post(idea["id"], "linkedin", True) == 0
    assert get_idea(idea["id"])["status"] == POSTED
    assert [row["status"] for row in get_post_history(idea["id"])] == [
        POSTED,
        POSTED,
    ]
    assert idea["id"] not in {row["id"] for row in get_ready_ideas()}


def test_failures_accumulate_until_the_attempt_is_terminal(db):
    idea = _queued_idea(["mastodon"])

    attempts = [
        record_post(idea["id"], "mastodon", False, error="boom")
        for _ in range(MAX_ATTEMPTS)
    ]

    assert attempts == list(range(1, MAX_ATTEMPTS + 1))
    stored = get_idea(idea["id"])
    assert (stored["status"], stored["attempt_count"]) == (FAILED, MAX_ATTEMPTS)
    assert {row["status"] for row in get_post_history(idea["id"])} == {FAILED}
    assert len(get_post_history(idea["id"])) == MAX_ATTEMPTS
    assert idea["id"] not in {row["id"] for row in get_ready_ideas()}


def test_a_success_resets_the_consecutive_failure_counter(db):
    idea = _queued_idea(["mastodon"])
    record_post(idea["id"], "mastodon", False, error="first")
    record_post(idea["id"], "mastodon", False, error="second")
    assert get_idea(idea["id"])["attempt_count"] == 2

    assert record_post(idea["id"], "mastodon", True) == 0

    stored = get_idea(idea["id"])
    assert (stored["status"], stored["attempt_count"]) == (POSTED, 0)
    assert [row["status"] for row in get_post_history(idea["id"])] == [
        POSTED,
        FAILED,
        FAILED,
    ]
