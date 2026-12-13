"""Per-draft approval: one row at a time, edits revoke, pause is explicit."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from autonomedia.core import database
from autonomedia.web.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "approval.db"))
    database.close_connection()
    database.init_db()
    yield TestClient(app)
    database.close_connection()


def _draft(idea_id: str, body: str) -> dict:
    return database.save_content(idea_id, "mastodon", body)


def test_approval_names_one_row_only(client):
    idea_id = database.store_idea("Topic", "Base.", ["mastodon"])
    older = _draft(idea_id, "First text.")
    newer = _draft(idea_id, "Second text.")

    response = client.post(f"/api/contents/{older['id']}/approve")

    assert response.status_code == 200
    assert response.json()["approved_at"] is not None
    approved_older = database.get_content(older["id"])
    approved_newer = database.get_content(newer["id"])
    assert approved_older is not None
    assert approved_newer is not None
    assert approved_older["approved_at"] is not None
    assert approved_newer["approved_at"] is None


def test_an_edit_revokes_every_earlier_approval(client):
    idea_id = database.store_idea("Topic", "Base.", ["mastodon"])
    first = _draft(idea_id, "First text.")
    assert client.post(f"/api/contents/{first['id']}/approve").status_code == 200

    third = _draft(idea_id, "Edited text.")

    revoked_first = database.get_content(first["id"])
    new_draft = database.get_content(third["id"])
    assert revoked_first is not None
    assert new_draft is not None
    assert revoked_first["approved_at"] is None
    assert new_draft["approved_at"] is None


def test_pause_requires_approval_and_resume_clears_it(client):
    idea_id = database.store_idea("Topic", "Base.", ["mastodon"])
    draft = _draft(idea_id, "Body.")

    blocked = client.post(f"/api/contents/{draft['id']}/pause")
    assert blocked.status_code == 409
    assert "approved" in blocked.json()["detail"]

    client.post(f"/api/contents/{draft['id']}/approve")
    paused = client.post(f"/api/contents/{draft['id']}/pause")
    assert paused.status_code == 200
    assert paused.json()["paused_at"] is not None
    assert paused.json()["approved_at"] is not None

    resumed = client.post(f"/api/contents/{draft['id']}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["paused_at"] is None
    assert resumed.json()["approved_at"] is not None


def test_unknown_content_is_404(client):
    assert client.post("/api/contents/999/approve").status_code == 404
    assert client.post("/api/contents/999/pause").status_code == 404
    assert client.post("/api/contents/999/resume").status_code == 404
