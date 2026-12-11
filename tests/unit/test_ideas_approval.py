"""Unit tests for the INC-13 approval surface.

Approval is the operation that makes an idea schedulable: it sets per-platform
verification and keeps the idea status truthful (``ready_to_post`` while at
least one platform is verified, ``pending_rewrite`` otherwise).
"""

import json

import pytest
from fastapi.testclient import TestClient

from autonomedia.core.database import (
    approve_idea,
    close_connection,
    get_idea,
    init_db,
    store_idea,
)
from autonomedia.core.status import PENDING_REWRITE, READY_TO_POST
from autonomedia.run_manual import main, parse_args
from autonomedia.web.main import app


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Run every query against a throwaway database file."""
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "approve.db"))
    init_db()
    try:
        yield
    finally:
        close_connection()


@pytest.fixture
def client(db) -> TestClient:
    return TestClient(app)


def make_idea(platforms: tuple[str, ...] = ("mastodon", "linkedin")) -> str:
    return store_idea("topic", "Base content.", list(platforms))


def test_approve_makes_idea_schedulable(client: TestClient) -> None:
    idea_id = make_idea()

    response = client.post(
        f"/api/ideas/{idea_id}/approve",
        json={"platform": "mastodon", "verified": True},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == idea_id
    assert data["status"] == READY_TO_POST
    assert data["verification_status"]["mastodon"]["verified"] is True
    assert data["platforms"] == ["mastodon", "linkedin"]

    # The stored status changed too: the scheduler must not rely on the
    # in-memory promotion inside get_ready_ideas.
    stored = get_idea(idea_id)
    assert stored is not None
    assert stored["status"] == READY_TO_POST
    assert json.loads(stored["verification_status"])["mastodon"]["verified"] is True

    ready = client.get("/api/ideas", params={"status": READY_TO_POST})
    assert any(idea["id"] == idea_id for idea in ready.json())


def test_revoking_every_platform_returns_idea_to_pending(client: TestClient) -> None:
    idea_id = make_idea()
    client.post(
        f"/api/ideas/{idea_id}/approve",
        json={"platform": "mastodon", "verified": True},
    )

    response = client.post(
        f"/api/ideas/{idea_id}/approve",
        json={"platform": "mastodon", "verified": False},
    )

    assert response.status_code == 200
    assert response.json()["status"] == PENDING_REWRITE
    assert response.json()["verification_status"]["mastodon"]["verified"] is False

    pending = client.get("/api/ideas", params={"status": PENDING_REWRITE})
    assert any(idea["id"] == idea_id for idea in pending.json())


def test_approve_unknown_idea_is_404(client: TestClient) -> None:
    response = client.post(
        "/api/ideas/does-not-exist/approve",
        json={"platform": "mastodon"},
    )
    assert response.status_code == 404


def test_approve_platform_not_targeted_is_422(client: TestClient) -> None:
    idea_id = make_idea(("mastodon",))

    response = client.post(
        f"/api/ideas/{idea_id}/approve",
        json={"platform": "linkedin", "verified": True},
    )

    assert response.status_code == 422
    stored = get_idea(idea_id)
    assert stored is not None
    assert json.loads(stored["verification_status"] or "{}") == {}
    assert stored["status"] == PENDING_REWRITE


def test_approve_is_idempotent(client: TestClient) -> None:
    idea_id = make_idea()

    first = client.post(
        f"/api/ideas/{idea_id}/approve",
        json={"platform": "mastodon", "verified": True},
    )
    second = client.post(
        f"/api/ideas/{idea_id}/approve",
        json={"platform": "mastodon", "verified": True},
    )

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()


def test_database_approve_returns_none_for_missing_idea(db) -> None:
    assert approve_idea("missing", "mastodon", True) is None


@pytest.mark.asyncio
async def test_cli_approve_marks_idea_ready(db) -> None:
    idea_id = make_idea()

    args = parse_args(["approve", idea_id, "mastodon"])
    await main(args)

    stored = get_idea(idea_id)
    assert stored is not None
    assert stored["status"] == READY_TO_POST


def test_cli_approve_forwards_arguments() -> None:
    args = parse_args(["approve", "idea-123", "linkedin", "--unverify"])

    assert args.idea_id == "idea-123"
    assert args.platform == "linkedin"
    assert args.unverify is True


@pytest.mark.asyncio
async def test_cli_approve_fails_on_unknown_idea(db) -> None:
    args = parse_args(["approve", "missing", "mastodon"])

    with pytest.raises(SystemExit):
        await main(args)


@pytest.mark.asyncio
async def test_cli_unverify_returns_idea_to_pending(db) -> None:
    idea_id = make_idea()
    await main(parse_args(["approve", idea_id, "mastodon"]))
    await main(parse_args(["approve", idea_id, "mastodon", "--unverify"]))

    stored = get_idea(idea_id)
    assert stored is not None
    assert stored["status"] == PENDING_REWRITE
