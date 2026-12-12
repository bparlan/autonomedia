"""Contract tests for the compose-only scheduler (M18S1/M18S2).

A green, verified platform stores the idea's draft and records exactly one
successful attempt carrying that draft's id. Non-green connections, unverified
platforms and missing profiles skip without history; a handler exception
records a failed attempt and never propagates out of ``process_idea``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from autonomedia import scheduler
from autonomedia.browser.session import write_session
from autonomedia.content.render import MODEL, PROVIDER
from autonomedia.core.config import settings
from autonomedia.core.database import (
    approve_idea,
    close_connection,
    get_idea,
    get_pool,
    get_post_history,
    init_db,
    latest_content,
    save_content,
    store_idea,
)
from autonomedia.core.platform.base import ProfileMissing
from autonomedia.core.status import FAILED, POSTED, READY_TO_POST


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Point the database and the browser profiles at throwaway paths."""
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "compose.db"))
    monkeypatch.setenv("BROWSER_DATA_DIR", str(tmp_path / "profiles"))
    init_db()
    try:
        yield get_pool()
    finally:
        close_connection()


@pytest.fixture
def no_sleep(monkeypatch):
    async def _sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(scheduler.asyncio, "sleep", _sleep)


@pytest.fixture
def handlers(monkeypatch):
    """A handler registry that records the text and profile each handler got."""
    calls: dict[str, list[tuple[str | None, str, str]]] = {}

    def register(platform: str, *, error: Exception | None = None, missing=False):
        class FakeHandler:
            def __init__(self, browser_data_dir, *, task_id=None):
                self.browser_data_dir = browser_data_dir
                self.task_id = task_id

            async def compose(self, text, options=None):
                calls.setdefault(platform, []).append(
                    (self.browser_data_dir, str(self.task_id), text)
                )
                if missing:
                    raise ProfileMissing(f"{platform}: profile missing")
                if error is not None:
                    raise error
                return {"status": "composed"}

        monkeypatch.setitem(scheduler.HANDLERS, platform, FakeHandler)

    return calls, register


def _green(platform: str, *, now: datetime | None = None) -> None:
    write_session(settings.profile_dir(platform), "@operator", now=now)


def _attempts(db, idea_id: str) -> list[dict]:
    rows = db.execute(
        "SELECT content_id, status, error_log FROM post_history "
        "WHERE idea_id = ? ORDER BY id",
        (idea_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _queued_idea(platforms: list[str], *, verified: bool = True) -> dict:
    idea_id = store_idea("topic", "Base content", platforms)
    if verified:
        for platform in platforms:
            approve_idea(idea_id, platform)
    return get_idea(idea_id)


async def test_green_verified_platform_composes_the_stored_draft(db, handlers):
    calls, register = handlers
    register("mastodon")
    _green("mastodon")
    idea = _queued_idea(["mastodon"])

    result = await scheduler.compose_platform(idea, "mastodon")

    assert result is True
    assert calls["mastodon"] == [
        (str(settings.profile_dir("mastodon")), idea["id"], "Base content")
    ]
    draft = latest_content(idea["id"], "mastodon")
    assert (draft["provider"], draft["model"]) == (PROVIDER, MODEL)
    attempts = _attempts(db, idea["id"])
    assert len(attempts) == 1
    assert attempts[0] == {
        "content_id": draft["id"],
        "status": POSTED,
        "error_log": None,
    }
    assert get_idea(idea["id"])["status"] == POSTED


@pytest.mark.parametrize("state", ["missing-profile", "expired"])
async def test_non_green_connection_skips_without_touching_history(
    db, handlers, state
):
    calls, register = handlers
    register("mastodon")
    if state == "expired":
        _green("mastodon", now=datetime.now(UTC) - timedelta(hours=25))
    idea = _queued_idea(["mastodon"])

    result = await scheduler.compose_platform(idea, "mastodon")

    assert result is False
    assert calls == {}
    assert get_post_history(idea["id"]) == []
    assert latest_content(idea["id"], "mastodon") is None


async def test_unverified_platform_is_not_composed(db, handlers):
    calls, register = handlers
    register("mastodon")
    _green("mastodon")
    idea = _queued_idea(["mastodon"], verified=False)

    result = await scheduler.compose_platform(idea, "mastodon")

    assert result is False
    assert calls == {}
    assert latest_content(idea["id"], "mastodon") is None


async def test_require_verified_false_composes_an_unverified_platform(db, handlers):
    calls, register = handlers
    register("mastodon")
    _green("mastodon")
    idea = _queued_idea(["mastodon"], verified=False)

    result = await scheduler.compose_platform(
        idea, "mastodon", require_verified=False
    )

    assert result is True
    assert calls["mastodon"][0][2] == "Base content"
    assert [row["status"] for row in get_post_history(idea["id"])] == [POSTED]


async def test_handler_exception_records_a_failed_attempt_and_returns_false(
    db, handlers
):
    _calls, register = handlers
    register("mastodon", error=RuntimeError("composer crashed"))
    _green("mastodon")
    idea = _queued_idea(["mastodon"])

    result = await scheduler.compose_platform(idea, "mastodon")

    assert result is False
    draft = latest_content(idea["id"], "mastodon")
    attempts = _attempts(db, idea["id"])
    assert len(attempts) == 1
    assert (attempts[0]["status"], attempts[0]["error_log"]) == (
        FAILED,
        "composer crashed",
    )
    assert attempts[0]["content_id"] == draft["id"]
    assert get_idea(idea["id"])["status"] == READY_TO_POST


async def test_missing_profile_is_a_skip_not_a_failed_attempt(db, handlers):
    _calls, register = handlers
    register("mastodon", missing=True)
    _green("mastodon")
    idea = _queued_idea(["mastodon"])

    result = await scheduler.compose_platform(idea, "mastodon")

    assert result is False
    assert get_post_history(idea["id"]) == []


async def test_process_idea_keeps_going_after_one_platform_fails(
    db, handlers, no_sleep
):
    calls, register = handlers
    register("mastodon", error=RuntimeError("boom"))
    register("linkedin")
    _green("mastodon")
    _green("linkedin")
    idea = _queued_idea(["mastodon", "linkedin"])

    await scheduler.process_idea(idea)

    assert list(calls) == ["mastodon", "linkedin"]
    history = {row["platform"]: row["status"] for row in get_post_history(idea["id"])}
    assert history == {"mastodon": FAILED, "linkedin": POSTED}
    assert get_idea(idea["id"])["status"] == READY_TO_POST


async def test_process_idea_explicit_platforms_bypass_the_verified_check(
    db, handlers, no_sleep
):
    calls, register = handlers
    register("mastodon")
    register("linkedin")
    _green("mastodon")
    _green("linkedin")
    idea = _queued_idea(["mastodon", "linkedin"], verified=False)

    await scheduler.process_idea(idea, platforms=["mastodon"])

    assert list(calls) == ["mastodon"]
    assert [row["platform"] for row in get_post_history(idea["id"])] == ["mastodon"]
    assert get_idea(idea["id"])["status"] == POSTED


async def test_existing_draft_is_reused_byte_for_byte(db, handlers):
    calls, register = handlers
    register("mastodon")
    _green("mastodon")
    idea = _queued_idea(["mastodon"])
    edited = "operator edited draft\nsecond line\n"
    saved = save_content(idea["id"], "mastodon", edited)

    assert await scheduler.compose_platform(idea, "mastodon") is True

    assert calls["mastodon"][0][2] == edited
    assert latest_content(idea["id"], "mastodon")["id"] == saved["id"]
    count = db.execute(
        "SELECT COUNT(*) FROM contents WHERE idea_id = ? AND platform = ?",
        (idea["id"], "mastodon"),
    ).fetchone()[0]
    assert count == 1
