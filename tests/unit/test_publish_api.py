"""Unit tests for the publish API: validate the gates, schedule one attempt.

The endpoint is the operator's only trigger. It must answer 202 without waiting
on a browser, refuse every unsafe state with its mapped 4xx, and hand the
background task the idea/platform/trigger the preflight just approved.
"""

import pytest
from fastapi.testclient import TestClient

from autonomedia.core.database import (
    approve_idea,
    claim_idea_for_publish,
    close_connection,
    get_idea,
    init_db,
    save_content,
    store_idea,
)
from autonomedia.core.status import PUBLISHING
from autonomedia.web.main import app
from autonomedia.web.routers import publish as publish_router


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Run every query against a throwaway database file."""
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "publish-api.db"))
    monkeypatch.setenv("PUBLISH_ENABLED", "true")
    monkeypatch.setenv("PUBLISH_MIN_INTERVAL_SECONDS", "0")
    init_db()
    try:
        yield
    finally:
        close_connection()


@pytest.fixture
def client(db) -> TestClient:
    return TestClient(app)


@pytest.fixture
def scheduled(monkeypatch) -> list[tuple[str, str, str]]:
    """Replace the browser-bound task with a recorder; return its calls."""
    calls: list[tuple[str, str, str]] = []

    async def fake_run_publish(
        idea_id: str, platform: str, trigger: str = "manual"
    ) -> dict:
        calls.append((idea_id, platform, trigger))
        return {"outcome": "published"}

    monkeypatch.setattr(publish_router, "run_publish", fake_run_publish)
    return calls


def make_ready_idea(
    *,
    platforms: tuple[str, ...] = ("mastodon",),
    approved_platform: str = "mastodon",
) -> str:
    idea_id = store_idea("topic", "Base content.", list(platforms))
    approve_idea(idea_id, approved_platform)
    save_content(idea_id, approved_platform, "Draft body.")
    return idea_id


def test_publish_accepts_and_schedules_exactly_one_attempt(
    client: TestClient, scheduled: list[tuple[str, str, str]]
) -> None:
    idea_id = make_ready_idea()

    response = client.post(
        f"/api/ideas/{idea_id}/publish", json={"platform": "mastodon"}
    )

    assert response.status_code == 202
    assert response.json() == {
        "idea_id": idea_id,
        "platform": "mastodon",
        "status": "publishing",
        "attempt": "scheduled",
    }
    assert scheduled == [(idea_id, "mastodon", "manual")]


@pytest.mark.parametrize("value", [None, "false", "0"])
def test_publish_rejects_when_kill_switch_is_off(
    client: TestClient,
    scheduled: list[tuple[str, str, str]],
    monkeypatch,
    value: str | None,
) -> None:
    idea_id = make_ready_idea()
    if value is None:
        monkeypatch.delenv("PUBLISH_ENABLED", raising=False)
    else:
        monkeypatch.setenv("PUBLISH_ENABLED", value)

    response = client.post(
        f"/api/ideas/{idea_id}/publish", json={"platform": "mastodon"}
    )

    assert response.status_code == 409
    assert scheduled == []


def test_publish_rejects_a_platform_the_idea_does_not_target(
    client: TestClient, scheduled: list[tuple[str, str, str]]
) -> None:
    idea_id = make_ready_idea(platforms=("linkedin",), approved_platform="linkedin")

    response = client.post(
        f"/api/ideas/{idea_id}/publish", json={"platform": "mastodon"}
    )

    assert response.status_code == 409
    assert "not targeted" in response.json()["detail"]
    assert scheduled == []


def test_publish_rejects_a_platform_without_an_implementation(
    client: TestClient, scheduled: list[tuple[str, str, str]]
) -> None:
    idea_id = make_ready_idea()

    response = client.post(
        f"/api/ideas/{idea_id}/publish", json={"platform": "myspace"}
    )

    assert response.status_code == 409
    assert "not implemented" in response.json()["detail"]
    assert scheduled == []


def test_publish_missing_idea_is_not_found(
    client: TestClient, scheduled: list[tuple[str, str, str]]
) -> None:
    response = client.post(
        "/api/ideas/does-not-exist/publish", json={"platform": "mastodon"}
    )

    assert response.status_code == 404
    assert scheduled == []


def test_second_request_cannot_schedule_a_second_attempt(
    client: TestClient, monkeypatch
) -> None:
    calls: list[tuple[str, str, str]] = []

    async def claiming_run_publish(
        idea_id: str, platform: str, trigger: str = "manual"
    ) -> dict:
        calls.append((idea_id, platform, trigger))
        # Mirror the real task: winning the claim is what excludes a second run.
        assert claim_idea_for_publish(idea_id) is True
        return {"outcome": "published"}

    monkeypatch.setattr(publish_router, "run_publish", claiming_run_publish)
    idea_id = make_ready_idea()

    first = client.post(
        f"/api/ideas/{idea_id}/publish", json={"platform": "mastodon"}
    )
    second = client.post(
        f"/api/ideas/{idea_id}/publish", json={"platform": "mastodon"}
    )

    assert first.status_code == 202
    assert get_idea(idea_id)["status"] == PUBLISHING
    assert second.status_code == 409
    assert calls == [(idea_id, "mastodon", "manual")]
