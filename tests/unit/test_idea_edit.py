"""Editing an idea: topic and base content change, drafts keep their text.

``PATCH /api/ideas/{id}`` reports which platforms carry drafts written from
the old text (so the page can offer a redraft) and which brand tokens name no
brand. Redrafting is the existing rerender route.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from autonomedia.content.brands import unknown_brand_keys
from autonomedia.core import events
from autonomedia.core.database import (
    approve_content,
    create_brand,
    get_idea,
    init_db,
    latest_content,
    save_content,
    store_idea,
)
from autonomedia.web.app import app


@pytest.fixture(autouse=True)
def _db():
    init_db()


@pytest.fixture
def client():
    return TestClient(app)


def _idea_with_draft() -> tuple[str, str]:
    idea_id = store_idea("Launch", "Old text.", ["mastodon", "bluesky"])
    content_id = save_content(idea_id, "mastodon", "Old draft.")["id"]
    approve_content(content_id)
    return idea_id, content_id


def test_edit_changes_text_and_keeps_drafts(client):
    idea_id, content_id = _idea_with_draft()

    response = client.patch(
        f"/api/ideas/{idea_id}", json={"base_content": "New {{brand:acme}} text."}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["changed"] == ["base_content"]
    assert body["drafted"] == ["mastodon"]  # bluesky has no draft yet
    assert body["unknown_brands"] == ["acme"]
    assert get_idea(idea_id)["base_content"] == "New {{brand:acme}} text."
    draft = latest_content(idea_id, "mastodon")
    assert draft["id"] == content_id and draft["approved_at"]  # untouched
    edited = events.recent(1, kinds=["idea.edited"])[0]
    assert edited["idea_id"] == idea_id
    assert edited["data"]["fields"] == ["base_content"]


def test_topic_only_edit_offers_no_redraft(client):
    idea_id, _ = _idea_with_draft()

    body = client.patch(f"/api/ideas/{idea_id}", json={"topic": " Relaunch "}).json()

    assert body["changed"] == ["topic"]
    assert body["drafted"] == []
    assert get_idea(idea_id)["topic"] == "Relaunch"


def test_an_unchanged_save_records_nothing(client):
    idea_id, _ = _idea_with_draft()

    body = client.patch(
        f"/api/ideas/{idea_id}", json={"topic": "Launch", "base_content": "Old text."}
    ).json()

    assert body["changed"] == []
    assert events.recent(1, kinds=["idea.edited"]) == []


@pytest.mark.parametrize(
    "payload", [{"topic": "   "}, {"base_content": "  \n "}, {"topic": ""}]
)
def test_empty_fields_are_refused(client, payload):
    idea_id, _ = _idea_with_draft()

    assert client.patch(f"/api/ideas/{idea_id}", json=payload).status_code == 422


def test_unknown_idea_is_404(client):
    assert client.patch("/api/ideas/nope", json={"topic": "x"}).status_code == 404


def test_redraft_after_edit_uses_the_new_text_and_resets_approval(client):
    idea_id, content_id = _idea_with_draft()
    client.patch(f"/api/ideas/{idea_id}", json={"base_content": "Fresh words."})

    response = client.post(f"/api/contents/{idea_id}/mastodon/rerender")

    assert response.status_code == 201
    draft = latest_content(idea_id, "mastodon")
    assert draft["id"] != content_id
    assert "Fresh words" in draft["body"]
    assert draft["approved_at"] is None  # back to review


def test_unknown_brand_keys_ignores_known_ones_case_insensitively():
    create_brand("Acme", "Acme Corp", None)

    text = "{{brand:acme}} and {{brand:ghost}} and {{brand:GHOST}}"

    assert unknown_brand_keys(text) == ["ghost"]


def test_the_list_order_does_not_move_when_a_draft_is_written(client):
    first = store_idea("Twin", "First text.", ["mastodon"])
    second = store_idea("Twin", "Second text.", ["mastodon"])
    before = [row["id"] for row in client.get("/api/ideas?q=Twin").json()]

    save_content(first, "mastodon", "A new draft for the older twin.")

    after = [row["id"] for row in client.get("/api/ideas?q=Twin").json()]
    assert before == after
    assert set(after) == {first, second}
