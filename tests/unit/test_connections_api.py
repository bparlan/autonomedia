"""Contract tests for /api/connections: status is derived from the profile.

The roster never echoes the stored ``connections.status`` column; it asks the
session plane whether the platform's profile is green, expired or
uninitialized right now.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from autonomedia.browser.connect import ConnectTimeoutError
from autonomedia.browser.session import session_path, write_session
from autonomedia.core import database
from autonomedia.core.status import EXPIRED, GREEN, UNINITIALIZED
from autonomedia.web.main import app
from autonomedia.web.routers import connections as connections_router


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


def test_roster_lists_every_declared_platform(client):
    rows = client.get("/api/connections").json()

    assert [row["platform"] for row in rows] == [
        "bluesky",
        "facebook_pages",
        "linkedin",
        "mastodon",
        "threads",
        "x",
    ]


def test_roster_offers_every_connectable_platform(client, tmp_path):
    """Threads, Bluesky and Facebook Pages have session connectors, so they
    appear as operable accounts awaiting a first connect."""
    for platform in ("threads", "bluesky", "facebook_pages"):
        database.upsert_connection(
            platform, str(tmp_path / "profiles" / platform), status=GREEN
        )
    rows = {row["platform"]: row for row in client.get("/api/connections").json()}

    for platform in ("threads", "bluesky", "facebook_pages"):
        assert rows[platform]["connectable"] is True
        assert rows[platform]["status"] == UNINITIALIZED
        assert rows[platform]["profile_path"] == str(tmp_path / "profiles" / platform)
        assert rows[platform]["label"]
    assert rows["mastodon"]["connectable"] is True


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
        "paused_at": None,
    }


def test_delete_connection_removes_only_that_platform(client):
    database.upsert_connection("mastodon", "/tmp/profiles/mastodon", status=GREEN)

    database.delete_connection("mastodon")

    assert database.get_connection("mastodon") is None
    assert [row["platform"] for row in database.list_connections()] == [
        "bluesky",
        "facebook_pages",
        "linkedin",
        "threads",
        "x",
    ]


def test_connect_rejects_a_whitespace_handle(client, monkeypatch):
    calls = []

    async def connect_stub(platform, *, handle):
        calls.append((platform, handle))
        return {"profile_path": ""}

    monkeypatch.setattr(connections_router, "connect", connect_stub)

    response = client.post(
        "/api/connections/mastodon/connect", json={"handle": "   "}
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "a handle is required to connect"
    assert calls == []


def test_connect_persists_the_trimmed_handle_and_derived_status(
    client, tmp_path, monkeypatch
):
    profile = tmp_path / "profiles" / "mastodon"
    written = {}

    async def connect_stub(platform, *, handle):
        session = write_session(profile, handle)
        written.update(session)
        database.upsert_connection(
            platform, str(profile), status=GREEN, last_check=session["verified_at"]
        )
        return {"profile_path": str(profile)}

    monkeypatch.setattr(connections_router, "connect", connect_stub)

    response = client.post(
        "/api/connections/mastodon/connect", json={"handle": "  operator  "}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["platform"] == "mastodon"
    assert body["profile_path"] == str(profile)
    assert body["status"] == GREEN
    assert body["handle"] == "operator"
    assert body["verified_at"] == written["verified_at"]

    roster_row = _connection(client, "mastodon")
    assert roster_row["profile_path"] == str(profile)
    assert roster_row["status"] == GREEN
    assert roster_row["handle"] == "operator"
    assert roster_row["verified_at"] == body["verified_at"]


def test_connect_maps_a_login_timeout_to_408(client, monkeypatch):
    async def connect_stub(platform, *, handle):
        raise ConnectTimeoutError(f"{platform}: login not detected within 300s")

    monkeypatch.setattr(connections_router, "connect", connect_stub)

    response = client.post(
        "/api/connections/mastodon/connect", json={"handle": "operator"}
    )

    assert response.status_code == 408
    assert response.json()["detail"] == "mastodon: login not detected within 300s"


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("post", "/api/connections/myspace/connect", {"json": {"handle": "operator"}}),
        ("post", "/api/connections/myspace/refresh", {}),
        ("delete", "/api/connections/myspace?confirm=true", {}),
    ],
)
def test_unknown_platform_is_404(client, method, path, kwargs):
    response = getattr(client, method)(path, **kwargs)

    assert response.status_code == 404
    assert response.json()["detail"] == "unknown platform: myspace"


def test_refresh_persists_the_derived_status_at_the_recorded_path(client, tmp_path):
    profile = tmp_path / "recorded" / "mastodon"
    database.upsert_connection(
        "mastodon",
        str(profile),
        status=EXPIRED,
        last_check="2000-01-01T00:00:00+00:00",
    )
    session = write_session(profile, "operator")

    response = client.post("/api/connections/mastodon/refresh")

    assert response.status_code == 200
    body = response.json()
    assert body["profile_path"] == str(profile)
    assert body["status"] == GREEN

    stored = database.get_connection("mastodon")
    assert stored["profile_path"] == str(profile)
    assert stored["status"] == GREEN
    assert datetime.fromisoformat(stored["last_check"]) == datetime.fromisoformat(
        session["verified_at"]
    )


@pytest.mark.parametrize("query", ["", "?confirm=false"])
def test_delete_without_confirm_leaves_the_profile_alone(client, tmp_path, query):
    profile = tmp_path / "recorded" / "mastodon"
    session = write_session(profile, "operator")
    database.upsert_connection(
        "mastodon", str(profile), status=GREEN, last_check=session["verified_at"]
    )

    response = client.delete(f"/api/connections/mastodon{query}")

    assert response.status_code == 400
    assert response.json()["detail"] == "removal requires confirm=true"
    assert session_path(profile).exists()
    assert database.get_connection("mastodon") == {
        "platform": "mastodon",
        "profile_path": str(profile),
        "status": GREEN,
        "last_check": session["verified_at"],
        "paused_at": None,
    }


def test_delete_wipes_the_recorded_profile_not_the_default(
    client, tmp_path, monkeypatch
):
    default_profile = tmp_path / "default" / "mastodon"
    monkeypatch.setenv("MASTODON_BROWSER_DATA_DIR", str(default_profile))
    profile = tmp_path / "recorded" / "mastodon"
    session = write_session(profile, "operator")
    database.upsert_connection(
        "mastodon", str(profile), status=GREEN, last_check=session["verified_at"]
    )

    response = client.delete("/api/connections/mastodon?confirm=true")

    assert response.status_code == 200
    body = response.json()
    assert body["profile_path"] == str(profile)
    assert body["status"] == UNINITIALIZED
    assert not session_path(profile).exists()
    assert not profile.exists()
    assert database.get_connection("mastodon") == {
        "platform": "mastodon",
        "profile_path": str(profile),
        "status": UNINITIALIZED,
        "last_check": None,
        "paused_at": None,
    }
