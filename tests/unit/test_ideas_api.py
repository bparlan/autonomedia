"""Unit tests for POST /api/ideas and GET /api/ideas?status=..."""

import pytest
from fastapi.testclient import TestClient

from autonomedia.core.database import close_connection, init_db
from autonomedia.web.main import app


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Run every query against a throwaway database file."""
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "ideas-api.db"))
    init_db()
    try:
        yield
    finally:
        close_connection()


@pytest.fixture
def client(db) -> TestClient:
    """Return test client for FastAPI app."""
    return TestClient(app)


# No async marker needed for TestClient
def test_post_ideas(client: TestClient):
    """POST /api/ideas should create idea and store with PENDING_REWRITE status."""
    response = client.post(
        "/api/ideas",
        json={
            "topic": "test topic",
            "content": "test content",
            "platforms": ["mastodon"],
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert "idea_id" in data
    assert data["topic"] == "test topic"
    assert data["status"] == "pending_rewrite"
    assert data["platforms"] == ["mastodon"]


# No async marker needed
def test_post_ideas_with_default_platform(client: TestClient):
    """POST /api/ideas without platforms should default to ['mastodon']."""
    response = client.post(
        "/api/ideas",
        json={"topic": "default topic", "content": "default content"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["platforms"] == ["mastodon"]


# No async marker needed
def test_get_ideas_by_status(client: TestClient):
    """GET /api/ideas?status=... should return ideas filtered by status."""
    # First create an idea
    create_response = client.post(
        "/api/ideas",
        json={"topic": "active idea", "content": "active content"},
    )
    assert create_response.status_code == 201
    idea_id = create_response.json()["idea_id"]

    # Then read it back by status
    response = client.get("/api/ideas", params={"status": "pending_rewrite"})
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert any(idea["id"] == idea_id for idea in data)

    # A non-matching status must not return the created idea (WHERE filters).
    other = client.get("/api/ideas", params={"status": "published"})
    assert other.status_code == 200
    other_data = other.json()
    assert all(idea["status"] == "published" for idea in other_data)
    assert not any(idea["id"] == idea_id for idea in other_data)


# No async marker needed
def test_get_ideas_no_status_returns_all(client: TestClient):
    """GET /api/ideas without status query param should return all ideas."""
    # Create two ideas
    client.post(
        "/api/ideas",
        json={"topic": "first idea", "content": "first content"},
    )
    client.post(
        "/api/ideas",
        json={"topic": "second idea", "content": "second content"},
    )

    # Fetch without filter
    response = client.get("/api/ideas")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 2
