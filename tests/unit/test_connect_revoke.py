"""Contract tests for the operator connect/revoke flows (M18S2).

``connect`` is the only writer of ``session.json`` and it writes only after
the platform itself verifies a signed-in account -- a live session cookie for
linkedin/x, the instance serving its authenticated deck entry point for
mastodon; a timeout leaves no session. ``revoke`` wipes the whole local profile
and returns the platform to ``uninitialized`` in the roster.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from autonomedia.browser import connect as connect_module
from autonomedia.browser.connect import ConnectTimeoutError, connect, revoke
from autonomedia.browser.session import SESSION_FILENAME, write_session
from autonomedia.core import database
from autonomedia.core.status import GREEN, UNINITIALIZED

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
MASTODON_COOKIE = {"name": "_mastodon_session", "value": "live-session"}


class FakeResponse:
    def __init__(self, status: int) -> None:
        self.status = status


class FakeRequest:
    def __init__(self, status: int) -> None:
        self.status = status
        self.calls: list[tuple[str, dict]] = []

    async def get(self, url: str, **kwargs) -> FakeResponse:
        self.calls.append((url, kwargs))
        return FakeResponse(self.status)


class FakePage:
    def __init__(self, *, deck_status: int = 200) -> None:
        self.request = FakeRequest(deck_status)

    async def goto(self, _url: str) -> None:
        return None


class FakeContext:
    """Minimal browser context exposing only what ``connect`` reads."""

    def __init__(self, cookies: list[dict], *, deck_status: int = 200) -> None:
        self._cookies = cookies
        self.pages = [FakePage(deck_status=deck_status)]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc_info) -> None:
        return None

    async def cookies(self) -> list[dict]:
        return self._cookies


def _factory(cookies: list[dict], *, deck_status: int = 200):
    return lambda *_args, **_kwargs: FakeContext(cookies, deck_status=deck_status)


@pytest.fixture
def profiles(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "connect.db"))
    monkeypatch.setattr(
        connect_module.settings, "profile_dir", lambda platform: tmp_path / platform
    )
    database.close_connection()
    database.init_db()
    yield tmp_path
    database.close_connection()


async def test_connect_writes_the_session_and_returns_green(profiles):
    profile = profiles / "mastodon"
    assert database.get_connection("mastodon") is not None

    result = await connect(
        "mastodon",
        handle="  operator  ",
        provider_factory=_factory([MASTODON_COOKIE]),
        now=NOW,
    )

    assert result["platform"] == "mastodon"
    assert result["handle"] == "operator"
    assert result["status"] == GREEN
    assert result["profile_path"] == str(profile)
    assert result["verified_at"] == NOW.isoformat()
    assert (profile / SESSION_FILENAME).is_file()
    record = database.get_connection("mastodon")
    assert record is not None
    assert record["last_check"] == NOW.isoformat()


async def test_connect_timeout_raises_and_writes_no_session(profiles):
    with pytest.raises(ConnectTimeoutError):
        await connect(
            "mastodon",
            handle="operator",
            provider_factory=_factory([], deck_status=302),
            wait_seconds=0,
        )

    profile = profiles / "mastodon"
    assert not (profile / SESSION_FILENAME).exists()
    assert connect_module.connection_status(profile) == UNINITIALIZED


async def test_connect_requires_a_handle_before_opening_a_browser(profiles):
    def _factory_that_must_not_run(*_args, **_kwargs):
        raise AssertionError("no browser may open without a handle")

    with pytest.raises(ValueError, match="handle is required"):
        await connect(
            "mastodon",
            handle="   ",
            provider_factory=_factory_that_must_not_run,
        )

    assert not (profiles / "mastodon" / SESSION_FILENAME).exists()


def test_revoke_wipes_the_profile_and_returns_uninitialized(profiles):
    profile = profiles / "mastodon"
    write_session(profile, "operator", now=NOW)
    (profile / "Cookies").write_text("browser state", encoding="utf-8")
    (profile / "Default").mkdir()

    result = revoke("mastodon")

    assert result == {
        "platform": "mastodon",
        "status": UNINITIALIZED,
        "profile_path": str(profile),
    }
    assert not profile.exists()
    record = database.get_connection("mastodon")
    assert record is not None
    assert connect_module.connection_status(record["profile_path"]) == UNINITIALIZED


def test_revoke_is_idempotent_when_no_profile_exists(profiles):
    assert not (profiles / "x").exists()

    result = revoke("x")

    assert result["status"] == UNINITIALIZED
    assert not (profiles / "x").exists()
