"""Contract tests for /api/connections: status is derived from the profile.

The roster never echoes the stored ``connections.status`` column; it asks the
session plane whether the platform's profile is green, expired or
uninitialized right now.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from autonomedia.browser.session import write_session
from autonomedia.core import database
from autonomedia.core.status import EXPIRED, GREEN, UNINITIALIZED
from autonomedia.web.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "connections.db"))
    database.close_connection()
    database.init_db()
    yield TestClient(app)
    database.close_connection()


def _connection(client: TestClient, platform: str) -> dict:
    rows = client.get("/api/connections").json()
    return {row["platform"]: row for row in rows}[platform]


def test_roster_derives_green_from_a_fresh_session(client, tmp_path):
    profile = tmp_path / "profiles" / "mastodon"
    database.upsert_connection(
        "mastodon", str(profile), status=UNINITIALIZED, last_check=None
    )
    write_session(profile, "operator")

    row = _connection(client, "mastodon")

    assert row["status"] == GREEN
    assert row["profile_path"] == str(profile)


def test_roster_derives_expired_from_an_old_session(client, tmp_path):
    profile = tmp_path / "profiles" / "mastodon"
    database.upsert_connection("mastodon", str(profile), status=GREEN)
    write_session(
        profile, "operator", now=datetime.now(UTC) - timedelta(hours=25)
    )

    assert _connection(client, "mastodon")["status"] == EXPIRED


def test_roster_derives_uninitialized_from_a_missing_profile(client, tmp_path):
    profile = tmp_path / "profiles" / "mastodon"
    database.upsert_connection("mastodon", str(profile), status=GREEN)

    assert _connection(client, "mastodon")["status"] == UNINITIALIZED


def test_roster_lists_every_seeded_platform(client):
    rows = client.get("/api/connections").json()

    assert [row["platform"] for row in rows] == ["linkedin", "mastodon", "x"]


def test_upsert_updates_one_row_per_platform(client, tmp_path):
    first = tmp_path / "profiles" / "mastodon"
    second = tmp_path / "profiles" / "mastodon-v2"

    database.upsert_connection("mastodon", str(first), status=GREEN, last_check="t1")
    database.upsert_connection(
        "mastodon", str(second), status=EXPIRED, last_check="t2"
    )

    rows = database.list_connections()
    assert [row["platform"] for row in rows].count("mastodon") == 1
    assert database.get_connection("mastodon") == {
        "platform": "mastodon",
        "profile_path": str(second),
        "status": EXPIRED,
        "last_check": "t2",
    }


def test_delete_connection_removes_only_that_platform(client):
    database.upsert_connection("mastodon", "/tmp/profiles/mastodon", status=GREEN)

    database.delete_connection("mastodon")

    assert database.get_connection("mastodon") is None
    assert [row["platform"] for row in database.list_connections()] == [
        "linkedin",
        "x",
    ]
