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


def _listed_idea(client: TestClient, idea_id: str) -> dict:
    rows = client.get("/api/ideas").json()
    return next(row for row in rows if row["id"] == idea_id)


def test_approval_names_one_row_only(client):
    idea_id = database.store_idea("Topic", "Base.", ["mastodon"])
    older = _draft(idea_id, "First text.")
    newer = _draft(idea_id, "Second text.")
    assert database.get_idea(idea_id)["status"] == "needs_review"

    response = client.post(f"/api/contents/{older['id']}/approve")

    assert response.status_code == 200
    assert database.get_idea(idea_id)["status"] == "ready_to_post"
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


def test_bulk_approval_takes_the_latest_row_per_platform(client):
    idea_id = database.store_idea("Topic", "Base.", ["mastodon", "linkedin"])
    database.save_content(idea_id, "mastodon", "First mastodon.")
    latest = database.save_content(idea_id, "mastodon", "Latest mastodon.")
    linkedin = database.save_content(idea_id, "linkedin", "Linkedin body.")

    response = client.post(f"/api/ideas/{idea_id}/approve-drafts")

    assert response.status_code == 200
    assert {row["id"] for row in response.json()["approved"]} == {
        latest["id"],
        linkedin["id"],
    }
    assert database.get_content(latest["id"])["approved_at"] is not None
    assert database.get_content(linkedin["id"])["approved_at"] is not None
    assert database.get_idea(idea_id)["status"] == "ready_to_post"


def test_platform_toggle_follows_stored_approvals(client):
    idea_id = database.store_idea("Topic", "Base.", ["mastodon", "linkedin"])
    database.save_content(idea_id, "mastodon", "Mastodon body.")
    database.save_content(idea_id, "linkedin", "Linkedin body.")
    assert database.get_idea(idea_id)["status"] == "needs_review"

    enabled = client.post(
        f"/api/ideas/{idea_id}/platforms/mastodon/publish",
        json={"enabled": True},
    )
    assert enabled.status_code == 200
    assert database.get_idea(idea_id)["status"] == "ready_to_post"

    disabled = client.post(
        f"/api/ideas/{idea_id}/platforms/mastodon/publish",
        json={"enabled": False},
    )
    assert disabled.status_code == 200
    assert database.get_idea(idea_id)["status"] == "needs_review"


def test_bulk_approval_never_approves_an_operator_edited_row(client):
    idea_id = database.store_idea("Topic", "Base.", ["mastodon", "linkedin"])
    database.save_content(idea_id, "mastodon", "Generated mastodon.")
    edited = database.save_content(
        idea_id,
        "mastodon",
        "Operator edited mastodon.",
        provider="operator",
        model="manual",
    )
    linkedin = database.save_content(idea_id, "linkedin", "Generated linkedin.")

    response = client.post(f"/api/ideas/{idea_id}/approve-drafts")

    assert response.status_code == 200
    body = response.json()
    assert [row["id"] for row in body["skipped"]] == [edited["id"]]
    assert [row["id"] for row in body["approved"]] == [linkedin["id"]]
    assert database.get_content(edited["id"])["approved_at"] is None


def test_untargeting_revokes_approval_and_repreview_needs_a_target(client):
    created = client.post(
        "/api/ideas",
        json={
            "topic": "Topic",
            "content": "Base.",
            "platforms": ["mastodon", "linkedin"],
        },
    )
    assert created.status_code == 201
    idea_id = created.json()["idea_id"]

    preview = client.post(f"/api/ideas/{idea_id}/preview", json={})
    assert preview.status_code == 200
    assert set(preview.json()["results"]) == {"mastodon", "linkedin"}

    approved = client.post(f"/api/ideas/{idea_id}/approve-drafts")
    assert approved.status_code == 200
    listed = _listed_idea(client, idea_id)
    assert listed["status"] == "ready_to_post"
    contents = {row["platform"]: row for row in listed["contents"]}
    # Approved; the scheduler may already find it eligible (plan D1).
    assert contents["mastodon"]["state"] in {"approved", "eligible"}
    assert contents["linkedin"]["state"] in {"approved", "eligible"}
    mastodon_id = contents["mastodon"]["id"]

    removed_mastodon = client.put(
        f"/api/ideas/{idea_id}/platforms/mastodon",
        json={"targeted": False},
    )
    assert removed_mastodon.status_code == 200
    assert removed_mastodon.json()["platforms"] == ["linkedin"]
    assert removed_mastodon.json()["status"] == "ready_to_post"

    listed = _listed_idea(client, idea_id)
    contents = {row["platform"]: row for row in listed["contents"]}
    assert contents["mastodon"]["state"] == "draft"
    assert contents["linkedin"]["state"] in {"approved", "eligible"}
    revoked = database.get_content(mastodon_id)
    assert revoked is not None
    assert revoked["approved_at"] is None
    assert revoked["paused_at"] is None

    removed_linkedin = client.put(
        f"/api/ideas/{idea_id}/platforms/linkedin",
        json={"targeted": False},
    )
    assert removed_linkedin.status_code == 200
    assert removed_linkedin.json()["platforms"] == []
    assert removed_linkedin.json()["status"] == "needs_review"
    still_approved = client.get("/api/contents?status=approved").json()
    assert [row for row in still_approved if row["idea_id"] == idea_id] == []

    restored = client.put(
        f"/api/ideas/{idea_id}/platforms/mastodon",
        json={"targeted": True},
    )
    assert restored.status_code == 200
    assert restored.json()["platforms"] == ["mastodon"]
    assert restored.json()["status"] == "needs_review"

    # Re-adding a target must not resurrect approval; drop it again so the
    # preview guard sees a genuinely target-less idea.
    dropped_again = client.put(
        f"/api/ideas/{idea_id}/platforms/mastodon",
        json={"targeted": False},
    )
    assert dropped_again.status_code == 200
    assert dropped_again.json()["platforms"] == []
    assert dropped_again.json()["status"] == "needs_review"

    blocked = client.post(f"/api/ideas/{idea_id}/preview", json={})
    assert blocked.status_code == 409
    assert "target platform" in blocked.json()["detail"].lower()
