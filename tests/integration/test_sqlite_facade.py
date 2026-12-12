"""End-to-end integration: real SQLite file, real compose-only runtime, no network.

INC-18 made the runtime compose-only: ``scheduler.process_idea`` and
``run_manual.compose_one_shot`` type the approved draft into platform composers
and never submit. These tests drive the shipped storage facade and both entry
points against a throwaway database with recording handlers, and pin the
contract that composing writes neither ``post_history`` rows nor idea status
changes. The database recorder is covered separately as a retained facility.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from autonomedia import run_manual, scheduler
from autonomedia.core import database
from autonomedia.core.platform.base import ProfileMissing
from autonomedia.core.status import FAILED, POSTED, READY_TO_POST

# Newline plus a trailing period and final newline: an accidental strip or
# rewrite of the draft is caught, not just an altered first line.
BASE_CONTENT = "Integration draft line one.\nSecond line mentions the launch.\n"


def recording_handler(platform: str, *, profile_missing: bool = False) -> type:
    """Build a compose-only handler double that records typed drafts.

    ``profile_missing`` makes ``compose`` raise ``ProfileMissing`` after
    recording the attempt, so tests can prove the scheduler isolates it.
    """

    class Handler:
        calls: list[str] = []

        def __init__(self, browser_data_dir, task_id=None, auth_token=None) -> None:
            self.browser_data_dir = browser_data_dir
            self.task_id = task_id
            self.auth_token = auth_token

        async def compose(self, content, options=None):
            Handler.calls.append(content)
            if profile_missing:
                raise ProfileMissing(f"no browser profile for {platform}")
            return {"status": "composed"}

    return Handler


@pytest.fixture
def sqlite_db(tmp_path, monkeypatch) -> Iterator[None]:
    """Point the façade at a fresh file database and reset the connection."""
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "integration.db"))
    database.close_connection()
    database.init_db()
    yield
    database.close_connection()


async def _no_sleep(_seconds: float) -> None:
    return None


async def test_store_approve_then_scheduler_composes_without_recording(
    sqlite_db, monkeypatch
) -> None:
    """The approved draft is typed verbatim; no history row and no status move."""
    mastodon = recording_handler("mastodon")
    monkeypatch.setitem(scheduler.HANDLERS, "mastodon", mastodon)
    monkeypatch.setattr(scheduler.asyncio, "sleep", _no_sleep)

    idea_id = database.store_idea("Integration topic", BASE_CONTENT, ["mastodon"])
    assert database.get_ready_ideas() == [], "unapproved idea must not be scheduled"

    approved = database.approve_idea(idea_id, "mastodon")
    assert approved is not None
    assert approved["status"] == READY_TO_POST
    ready = database.get_ready_ideas()
    assert [idea["id"] for idea in ready] == [idea_id]

    await scheduler.process_idea(ready[0])

    assert mastodon.calls == [BASE_CONTENT]
    assert database.get_post_history(idea_id) == []
    after = database.get_idea(idea_id)
    assert after is not None
    assert after["status"] == approved["status"]


async def test_unverified_platform_is_never_composed(sqlite_db, monkeypatch) -> None:
    """A verified platform composes; the unverified one is never touched."""
    mastodon = recording_handler("mastodon")
    linkedin = recording_handler("linkedin")
    monkeypatch.setitem(scheduler.HANDLERS, "mastodon", mastodon)
    monkeypatch.setitem(scheduler.HANDLERS, "linkedin", linkedin)
    monkeypatch.setattr(scheduler.asyncio, "sleep", _no_sleep)

    idea_id = database.store_idea(
        "Integration topic", BASE_CONTENT, ["mastodon", "linkedin"]
    )
    approved = database.approve_idea(idea_id, "mastodon")
    assert approved is not None
    assert approved["status"] == READY_TO_POST

    await scheduler.process_idea(database.get_ready_ideas()[0])

    assert mastodon.calls == [BASE_CONTENT]
    assert linkedin.calls == []
    assert database.get_post_history(idea_id) == []


async def test_profile_missing_is_swallowed_and_next_platform_composes(
    sqlite_db, monkeypatch
) -> None:
    """A missing profile on one platform cannot stop the other from composing."""
    missing = recording_handler("mastodon", profile_missing=True)
    linkedin = recording_handler("linkedin")
    monkeypatch.setitem(scheduler.HANDLERS, "mastodon", missing)
    monkeypatch.setitem(scheduler.HANDLERS, "linkedin", linkedin)
    monkeypatch.setattr(scheduler.asyncio, "sleep", _no_sleep)

    idea_id = database.store_idea(
        "Integration topic", BASE_CONTENT, ["mastodon", "linkedin"]
    )
    database.approve_idea(idea_id, "mastodon")
    approved = database.approve_idea(idea_id, "linkedin")
    assert approved is not None
    assert approved["status"] == READY_TO_POST

    await scheduler.process_idea(database.get_ready_ideas()[0])

    assert missing.calls == [BASE_CONTENT], "the missing-profile platform was tried"
    assert linkedin.calls == [BASE_CONTENT], "the next platform still composed"
    assert database.get_post_history(idea_id) == []
    after = database.get_idea(idea_id)
    assert after is not None
    assert after["status"] == approved["status"]


async def test_compose_one_shot_composes_without_history(
    sqlite_db, monkeypatch
) -> None:
    """The manual one-shot types the draft into the composer and records nothing."""
    mastodon = recording_handler("mastodon")
    monkeypatch.setattr(run_manual, "MastodonHandler", mastodon)

    content = "Manual draft for the launch announcement"
    idea_id = database.store_idea("Manual topic", content, ["mastodon"])
    approved = database.approve_idea(idea_id, "mastodon")
    assert approved is not None

    await run_manual.compose_one_shot(idea_id, ["mastodon"])

    assert mastodon.calls == [content]
    assert database.get_post_history(idea_id) == []
    after = database.get_idea(idea_id)
    assert after is not None
    assert after["status"] == approved["status"]


def test_record_post_is_retained_and_appends_newest_first(sqlite_db) -> None:
    """The direct database recorder still appends one row per attempt, newest first."""
    idea_id = database.store_idea("Integration topic", BASE_CONTENT, ["mastodon"])
    database.approve_idea(idea_id, "mastodon")

    database.record_post(idea_id, "mastodon", True, url="https://example.test/first")
    database.record_post(idea_id, "mastodon", False, error="composer crashed")

    rows = database.get_post_history(idea_id)
    assert [
        (row["platform"], row["status"], row["error_log"], row["published_url"])
        for row in rows
    ] == [
        ("mastodon", FAILED, "composer crashed", None),
        ("mastodon", POSTED, None, "https://example.test/first"),
    ]
