"""Contract tests for /api/contents: drafts are append-only specs.

An edit never mutates an earlier draft: it stores a new row with the next
``v<N>`` spec id, the filtered list returns both, and ``latest_content``
resolves the newest one. Empty edits are rejected without writing a row.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from autonomedia.core import database
from autonomedia.web.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "contents.db"))
    database.close_connection()
    database.init_db()
    yield TestClient(app)
    database.close_connection()


def _idea_id(topic: str = "Contents topic") -> str:
    return database.store_idea(topic, "Base content.", ["mastodon"])


def _edit(client: TestClient, idea_id: str, platform: str, body: str):
    return client.put(f"/api/contents/{idea_id}/{platform}", json={"body": body})


def test_edit_appends_a_new_spec_and_keeps_the_previous_row(client):
    idea_id = _idea_id()

    first = _edit(client, idea_id, "mastodon", "  First draft.  ")
    second = _edit(client, idea_id, "mastodon", "Second draft.")

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["spec_id"] == "v1"
    assert first.json()["body"] == "First draft."
    assert second.json()["spec_id"] == "v2"
    assert second.json()["body"] == "Second draft."

    drafts = database.get_contents(idea_id)
    assert [(draft["spec_id"], draft["body"]) for draft in drafts] == [
        ("v1", "First draft."),
        ("v2", "Second draft."),
    ]


def test_editing_an_approved_idea_revokes_approval(client):
    idea_id = _idea_id()
    _edit(client, idea_id, "mastodon", "First draft.")
    database.approve_idea(idea_id, "mastodon")
    assert database.get_idea(idea_id)["status"] == "ready_to_post"

    _edit(client, idea_id, "mastodon", "Changed after approval.")

    stored = database.get_idea(idea_id)
    assert stored["status"] == "pending_rewrite"
    assert stored["approved_at"] is None


def test_latest_content_returns_the_newest_spec(client):
    idea_id = _idea_id()
    _edit(client, idea_id, "mastodon", "First draft.")
    second = _edit(client, idea_id, "mastodon", "Second draft.").json()

    latest = database.latest_content(idea_id, "mastodon")

    assert latest is not None
    assert latest["id"] == second["id"]
    assert latest["spec_id"] == "v2"
    assert latest["body"] == "Second draft."


def test_spec_ids_are_independent_per_platform(client):
    idea_id = _idea_id()
    database.store_idea("Other topic", "Other base.", ["linkedin"])

    assert _edit(client, idea_id, "mastodon", "First.").json()["spec_id"] == "v1"
    assert _edit(client, idea_id, "linkedin", "Second.").json()["spec_id"] == "v1"
    assert _edit(client, idea_id, "mastodon", "Third.").json()["spec_id"] == "v2"


def test_contents_list_filters_by_idea(client):
    idea_id = _idea_id("Filtered topic")
    other_id = _idea_id("Other topic")
    _edit(client, idea_id, "mastodon", "Filtered draft.")
    _edit(client, other_id, "mastodon", "Other draft.")

    response = client.get("/api/contents", params={"idea_id": idea_id})

    assert response.status_code == 200
    assert [(row["idea_id"], row["body"]) for row in response.json()] == [
        (idea_id, "Filtered draft.")
    ]


def test_latest_content_orders_by_spec_number_not_created_at(client):
    idea_id = _idea_id()
    newest = database.save_content(
        idea_id,
        "mastodon",
        "Second spec.",
        spec_id="v2",
        provider="template",
        model="v1",
    )
    stale = database.save_content(
        idea_id,
        "mastodon",
        "First spec.",
        spec_id="v1",
        provider="template",
        model="v1",
    )
    database.get_pool().execute(
        "UPDATE contents SET created_at = '2999-01-01 00:00:00' WHERE id = ?",
        (stale["id"],),
    )
    database.get_pool().commit()

    latest = database.latest_content(idea_id, "mastodon")

    assert latest is not None
    assert (latest["id"], latest["spec_id"]) == (newest["id"], "v2")


def test_latest_content_is_scoped_to_the_platform(client):
    idea_id = _idea_id()
    _edit(client, idea_id, "mastodon", "Mastodon one.")
    _edit(client, idea_id, "mastodon", "Mastodon two.")
    _edit(client, idea_id, "linkedin", "LinkedIn one.")

    assert database.latest_content(idea_id, "mastodon")["body"] == "Mastodon two."
    assert database.latest_content(idea_id, "linkedin")["body"] == "LinkedIn one."


def test_contents_list_without_a_filter_returns_every_idea(client):
    idea_id = _idea_id("First topic")
    other_id = _idea_id("Second topic")
    _edit(client, idea_id, "mastodon", "First idea draft.")
    _edit(client, other_id, "mastodon", "Second idea draft.")

    rows = client.get("/api/contents").json()

    assert {(row["idea_id"], row["body"]) for row in rows} == {
        (idea_id, "First idea draft."),
        (other_id, "Second idea draft."),
    }


def test_empty_edit_is_rejected_and_writes_nothing(client):
    idea_id = _idea_id()

    response = _edit(client, idea_id, "mastodon", "   \n\t ")

    assert response.status_code == 422
    assert response.json()["detail"] == "body must not be empty"
    assert database.get_contents(idea_id) == []


def test_edit_unknown_platform_is_404_and_writes_nothing(client):
    idea_id = _idea_id()

    response = _edit(client, idea_id, "myspace", "Draft for a non-platform.")

    assert response.status_code == 404
    assert response.json()["detail"] == "unknown platform: myspace"
    assert database.get_contents(idea_id) == []


def test_edit_unknown_idea_is_404(client):
    missing_id = "00000000-0000-0000-0000-000000000000"

    response = _edit(client, missing_id, "mastodon", "Draft.")

    assert response.status_code == 404
    assert response.json()["detail"].startswith("unknown idea:")
