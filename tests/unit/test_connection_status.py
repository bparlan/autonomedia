"""Contract tests for the local session plane (M18S2).

``connection_status`` is a pure read of ``session.json``: green, expired and
uninitialized are derived locally (a damaged file stays uninitialized), and no
status read may launch a browser or touch the network.
"""

from __future__ import annotations

import json
import socket
from datetime import UTC, datetime, timedelta

import pytest

from autonomedia.browser import connect as connect_module
from autonomedia.browser import provider as provider_module
from autonomedia.browser.session import (
    FIELDS,
    SESSION_FILENAME,
    SESSION_TTL,
    connection_status,
    delete_session,
    read_session,
    write_session,
)
from autonomedia.core.status import EXPIRED, GREEN, UNINITIALIZED

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def _profile_with_session(tmp_path, **session):
    profile = tmp_path / "profiles" / "mastodon"
    profile.mkdir(parents=True)
    payload = {
        "handle": "operator",
        "verified_at": NOW.isoformat(),
        **{"user_agent": "ua", "viewport": {"width": 1440, "height": 900}},
        **session,
    }
    (profile / SESSION_FILENAME).write_text(json.dumps(payload), encoding="utf-8")
    return profile


def test_missing_directory_is_uninitialized(tmp_path):
    assert connection_status(tmp_path / "absent") == UNINITIALIZED


def test_empty_directory_is_uninitialized(tmp_path):
    profile = tmp_path / "profiles" / "mastodon"
    profile.mkdir(parents=True)
    assert connection_status(profile) == UNINITIALIZED


def test_directory_without_session_file_is_uninitialized(tmp_path):
    profile = tmp_path / "profiles" / "mastodon"
    profile.mkdir(parents=True)
    (profile / "Cookies").write_text("browser state", encoding="utf-8")
    assert connection_status(profile) == UNINITIALIZED


@pytest.mark.parametrize(
    "raw",
    ["", "{not json", "[]", '"handle"'],
    ids=["empty", "truncated", "list", "string"],
)
def test_corrupt_session_file_is_uninitialized(tmp_path, raw):
    profile = tmp_path / "profiles" / "mastodon"
    profile.mkdir(parents=True)
    (profile / SESSION_FILENAME).write_text(raw, encoding="utf-8")
    assert connection_status(profile) == UNINITIALIZED


def test_session_without_handle_is_uninitialized(tmp_path):
    profile = _profile_with_session(tmp_path, handle="")
    assert connection_status(profile, now=NOW) == UNINITIALIZED


def test_fresh_session_is_green(tmp_path):
    profile = _profile_with_session(tmp_path)
    assert connection_status(profile, now=NOW) == GREEN


def test_session_inside_the_ttl_is_green(tmp_path):
    profile = _profile_with_session(
        tmp_path, verified_at=(NOW - SESSION_TTL + timedelta(seconds=1)).isoformat()
    )
    assert connection_status(profile, now=NOW) == GREEN


def test_session_exactly_at_the_ttl_is_expired(tmp_path):
    verified_at = (NOW - SESSION_TTL).isoformat()
    profile = _profile_with_session(tmp_path, verified_at=verified_at)
    assert connection_status(profile, now=NOW) == EXPIRED


def test_session_past_the_ttl_is_expired(tmp_path):
    profile = _profile_with_session(
        tmp_path, verified_at=(NOW - SESSION_TTL - timedelta(seconds=1)).isoformat()
    )
    assert connection_status(profile, now=NOW) == EXPIRED


def test_unparsable_verified_at_is_expired_not_green(tmp_path):
    profile = _profile_with_session(tmp_path, verified_at="not-a-timestamp")
    assert connection_status(profile, now=NOW) == EXPIRED


def test_status_read_launches_no_browser_and_no_network(tmp_path, monkeypatch):
    profile = _profile_with_session(tmp_path)

    def _forbidden(*_args, **_kwargs):
        raise AssertionError("connection_status must not start a browser or network")

    monkeypatch.setattr(connect_module, "connect", _forbidden)
    monkeypatch.setattr(provider_module, "BrowserProvider", _forbidden)
    monkeypatch.setattr(socket, "create_connection", _forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", _forbidden)

    assert connection_status(profile, now=NOW) == GREEN


def test_written_session_payload_is_allowlisted(tmp_path):
    profile = tmp_path / "profiles" / "mastodon"

    payload = write_session(profile, "operator", now=NOW)

    assert set(payload) == set(FIELDS)
    assert payload["handle"] == "operator"
    assert read_session(profile) == payload


def test_read_session_drops_unlisted_keys(tmp_path):
    profile = tmp_path / "profiles" / "mastodon"
    profile.mkdir(parents=True)
    (profile / SESSION_FILENAME).write_text(
        json.dumps(
            {
                "handle": "operator",
                "verified_at": NOW.isoformat(),
                "user_agent": "ua",
                "viewport": {"width": 1440, "height": 900},
                "cookies": [{"name": "sid", "value": "secret"}],
                "auth_token": "secret",
            }
        ),
        encoding="utf-8",
    )

    session = read_session(profile)

    assert set(session) == set(FIELDS)
    assert "cookies" not in session
    assert "auth_token" not in session


def test_delete_session_reports_whether_it_removed_one(tmp_path):
    profile = tmp_path / "profiles" / "mastodon"
    write_session(profile, "operator", now=NOW)

    assert delete_session(profile) is True
    assert not (profile / SESSION_FILENAME).exists()
    assert delete_session(profile) is False
