"""The publishing column can add a target and generate its first draft.

The control must not turn "add this platform" into "publish this platform":
the API stores a target and a draft, while approval stays on the separate
publish switch. A failed rewrite leaves a retryable target, not an empty
approved post.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from autonomedia.ai.freellmapi import Rewrite, RewriteError
from autonomedia.content import drafts
from autonomedia.core import database
from autonomedia.core.database import close_connection, get_idea, init_db, store_idea
from autonomedia.web.main import app


@pytest.fixture
def db(tmp_path, monkeypatch):
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "platform-draft.db"))
    init_db()
    try:
        yield database.get_pool()
    finally:
        close_connection()


@pytest.fixture
def client(db) -> TestClient:
    return TestClient(app)


def _idea_id(platforms: list[str] | None = None) -> str:
    return store_idea("Launch topic", "Base content", platforms or ["mastodon"])


def _counts(db, idea_id: str) -> tuple[int, int]:
    drafts_count = db.execute("SELECT COUNT(*) FROM contents").fetchone()[0]
    row = db.execute("SELECT platforms FROM ideas WHERE id = ?", (idea_id,)).fetchone()
    return drafts_count, len(json.loads(row[0]))


def test_prepare_draft_adds_target_and_stores_draft_without_approval(
    db, client: TestClient, monkeypatch
):
    idea_id = _idea_id()

    async def fake_rewrite(*args, **kwargs):
        return Rewrite("model body", "fake-provider", "fake-model")

    monkeypatch.setattr(drafts, "rewrite_for_platform", fake_rewrite)

    response = client.post(f"/api/ideas/{idea_id}/platforms/linkedin/draft")

    assert response.status_code == 200
    payload = response.json()
    assert payload["idea"]["platforms"] == ["mastodon", "linkedin"]
    assert payload["idea"]["status"] == "needs_review"
    assert payload["draft"]["provider"] == "fake-provider"
    assert payload["draft"]["approved_at"] is None

    stored = get_idea(idea_id)
    assert stored is not None
    assert stored["status"] != "ready_to_post"
    assert stored["approved_at"] is None
    assert _counts(db, idea_id) == (1, 2)


def test_prepare_draft_is_idempotent_for_target_and_draft(
    db, client: TestClient, monkeypatch
):
    idea_id = _idea_id()

    async def fake_rewrite(*args, **kwargs):
        return Rewrite("model body", "fake-provider", "fake-model")

    monkeypatch.setattr(drafts, "rewrite_for_platform", fake_rewrite)

    first = client.post(f"/api/ideas/{idea_id}/platforms/linkedin/draft")
    second = client.post(f"/api/ideas/{idea_id}/platforms/linkedin/draft")

    assert first.status_code == second.status_code == 200
    assert second.json()["idea"]["platforms"] == ["mastodon", "linkedin"]
    assert second.json()["draft"]["body"] == first.json()["draft"]["body"]
    assert _counts(db, idea_id) == (1, 2)


def test_prepare_draft_rejects_unknown_platform_without_changing_targets(
    db, client: TestClient
):
    idea_id = _idea_id()

    response = client.post(f"/api/ideas/{idea_id}/platforms/nope/draft")

    assert response.status_code == 422
    stored = get_idea(idea_id)
    assert stored is not None
    assert stored["platforms"] == '["mastodon"]'
    assert _counts(db, idea_id) == (0, 1)


def test_prepare_draft_unknown_idea_is_404(client: TestClient):
    response = client.post("/api/ideas/missing/platforms/linkedin/draft")

    assert response.status_code == 404


def test_failed_rewrite_leaves_a_retryable_target_and_no_draft(
    db, client: TestClient, monkeypatch
):
    idea_id = _idea_id()

    async def boom(*args, **kwargs):
        raise RewriteError("gateway down")

    monkeypatch.setattr(drafts, "rewrite_for_platform", boom)

    response = client.post(f"/api/ideas/{idea_id}/platforms/linkedin/draft")

    assert response.status_code == 502
    stored = get_idea(idea_id)
    assert stored is not None
    assert stored["platforms"] == '["mastodon", "linkedin"]'
    assert stored["approved_at"] is None
    assert _counts(db, idea_id) == (0, 2)
