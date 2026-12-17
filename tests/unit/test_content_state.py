"""P3.2: one content state (plan D1), with a test per transition.

draft → approved → eligible → published → used; side states paused,
needs_review, failed, archived. The pure function is tested first, then each
transition through the real database, the Contents API and the queue.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from autonomedia import lifecycle
from autonomedia.core import content_state as cs
from autonomedia.core.database import (
    approve_content,
    archive_idea,
    claim_content_for_publish,
    close_connection,
    finish_publish_attempt,
    get_content,
    init_db,
    pause_content,
    pause_idea,
    pause_platform,
    resume_content,
    save_content,
    store_idea,
    unarchive_idea,
)
from autonomedia.core.status import FAILED, NEEDS_AUTH, NEEDS_REVIEW, PUBLISHED
from autonomedia.publish import record_link
from autonomedia.scheduler import schedule_view
from autonomedia.web.main import app

POST = "https://mastodon.social/@operator/111"


@pytest.fixture
def db(tmp_path, monkeypatch):
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "states.db"))
    init_db()
    try:
        yield
    finally:
        close_connection()


def state_of(content_id: str, *, eligible: bool = False) -> str:
    row = get_content(content_id)
    assert row is not None
    return cs.content_state(row, eligible=eligible)


def draft() -> tuple[str, str]:
    idea_id = store_idea("Topic", "Base content.", ["mastodon"])
    return idea_id, save_content(idea_id, "mastodon", "Draft body.")["id"]


def attempt(content_id: str, status: str, url: str | None = None) -> int:
    attempt_id = claim_content_for_publish(content_id)
    assert attempt_id is not None
    finish_publish_attempt(attempt_id, content_id, status, url=url, error="x")
    return attempt_id


# --- the pure function -----------------------------------------------------------
APPROVED_ROW = {"approved_at": "2026-12-17T10:00:00"}


@pytest.mark.parametrize(
    ("facts", "kwargs", "expected"),
    [
        ({}, {}, cs.DRAFT),
        (APPROVED_ROW, {}, cs.APPROVED),
        (APPROVED_ROW, {"eligible": True}, cs.ELIGIBLE),
        ({**APPROVED_ROW, "published_count": 1}, {"eligible": True}, cs.PUBLISHED),
        ({**APPROVED_ROW, "published_count": 1, "is_latest": False}, {}, cs.USED),
        ({"published_count": 1, "is_latest": False, "paused_at": "t"}, {}, cs.USED),
        (
            {**APPROVED_ROW, "idea_archived_at": "t", "published_count": 1},
            {},
            cs.ARCHIVED,
        ),
        ({**APPROVED_ROW, "paused_at": "t"}, {"eligible": True}, cs.PAUSED),
        ({**APPROVED_ROW, "idea_paused_at": "t"}, {}, cs.PAUSED),
        ({**APPROVED_ROW, "platform_paused_at": "t"}, {}, cs.PAUSED),
        ({"paused_at": "t"}, {}, cs.PAUSED),  # a paused draft is paused
        ({**APPROVED_ROW, "last_attempt_status": "needs_review"}, {}, cs.NEEDS_REVIEW),
        ({**APPROVED_ROW, "last_attempt_status": "failed"}, {}, cs.FAILED),
        ({**APPROVED_ROW, "last_attempt_status": "needs_auth"}, {}, cs.FAILED),
        ({**APPROVED_ROW, "last_attempt_status": "interrupted"}, {}, cs.FAILED),
        ({**APPROVED_ROW, "is_latest": False, "paused_at": "t"}, {}, cs.ARCHIVED),
        # An attempt in flight changes nothing until it ends.
        ({**APPROVED_ROW, "last_attempt_status": "attempting"}, {}, cs.APPROVED),
        # The last attempt decides: a failed repost after a published post.
        (
            {**APPROVED_ROW, "published_count": 1, "last_attempt_status": "failed"},
            {},
            cs.FAILED,
        ),
    ],
)
def test_content_state_follows_its_precedence(facts, kwargs, expected):
    assert cs.content_state(facts, **kwargs) == expected


def test_the_vocabulary_is_the_plans():
    assert cs.MAIN_LINE == ("draft", "approved", "eligible", "published", "used")
    assert cs.SIDE_STATES == ("paused", "needs_review", "failed", "archived")


# --- transitions through the database --------------------------------------------
def test_draft_to_approved_to_eligible(db):
    _idea_id, content_id = draft()
    assert state_of(content_id) == cs.DRAFT
    approve_content(content_id)
    assert state_of(content_id) == cs.APPROVED
    assert state_of(content_id, eligible=True) == cs.ELIGIBLE


def test_eligible_to_published_on_a_proven_post(db):
    _idea_id, content_id = draft()
    approve_content(content_id)
    attempt(content_id, PUBLISHED, url=POST)
    assert state_of(content_id, eligible=True) == cs.PUBLISHED


def test_published_to_used_when_a_fresh_rewrite_supersedes_it(db):
    idea_id, old_id = draft()
    approve_content(old_id)
    attempt(old_id, PUBLISHED, url=POST)
    assert cs.is_spent(get_content(old_id))
    new_id = save_content(idea_id, "mastodon", "A fresh rewrite.")["id"]
    assert state_of(old_id) == cs.USED
    assert state_of(new_id) == cs.DRAFT


def test_archiving_an_idea_archives_every_draft_and_unarchiving_restores_them(db):
    idea_id, content_id = draft()
    approve_content(content_id)
    archive_idea(idea_id)
    assert state_of(content_id) == cs.ARCHIVED
    unarchive_idea(idea_id)
    assert state_of(content_id) == cs.APPROVED


def test_pause_and_resume_at_every_scope(db):
    idea_id, content_id = draft()
    approve_content(content_id)
    pause_content(content_id)
    assert state_of(content_id) == cs.PAUSED
    resume_content(content_id)
    assert state_of(content_id) == cs.APPROVED
    pause_idea(idea_id)
    assert state_of(content_id) == cs.PAUSED


def test_a_paused_platform_pauses_its_content(db):
    _idea_id, content_id = draft()
    approve_content(content_id)
    pause_platform("mastodon")
    assert state_of(content_id) == cs.PAUSED


def test_an_unproven_post_is_needs_review_until_its_link_is_recorded(db):
    _idea_id, content_id = draft()
    approve_content(content_id)
    attempt_id = attempt(content_id, NEEDS_REVIEW)
    assert state_of(content_id) == cs.NEEDS_REVIEW
    record_link(content_id, attempt_id, POST)
    assert state_of(content_id) == cs.PUBLISHED


@pytest.mark.parametrize("status", [FAILED, NEEDS_AUTH])
def test_a_failed_attempt_is_failed_and_a_retry_can_publish(db, status):
    _idea_id, content_id = draft()
    approve_content(content_id)
    attempt(content_id, status)
    assert state_of(content_id) == cs.FAILED
    attempt(content_id, PUBLISHED, url=POST)
    assert state_of(content_id) == cs.PUBLISHED


def test_an_edit_archives_the_old_spec_and_starts_a_new_draft(db):
    idea_id, old_id = draft()
    approve_content(old_id)
    new_id = save_content(idea_id, "mastodon", "Edited body.")["id"]
    assert state_of(old_id) == cs.ARCHIVED
    assert state_of(new_id) == cs.DRAFT


# --- every surface reads the same state ------------------------------------------
def test_the_queue_and_lifecycle_agree_on_eligibility(db):
    _idea_id, content_id = draft()
    approve_content(content_id)
    (row,) = [r for r in schedule_view()["rows"] if r["content_id"] == content_id]
    (stated,) = lifecycle.with_states([get_content(content_id)])
    expected = cs.ELIGIBLE if row["eligible"] else cs.APPROVED
    assert row["content_state"] == stated["state"] == expected


def test_the_contents_api_returns_and_filters_by_state(db):
    idea_id, content_id = draft()
    other = store_idea("Other", "Base.", ["mastodon"])
    save_content(other, "mastodon", "Other body.")
    approve_content(content_id)
    pause_content(content_id)
    client = TestClient(app)

    listed = client.get("/api/contents").json()
    assert {row["id"]: row["state"] for row in listed}[content_id] == cs.PAUSED
    paused = client.get("/api/contents?status=paused").json()
    assert [row["id"] for row in paused] == [content_id]
    assert len(client.get("/api/contents?status=draft").json()) == 1
    assert client.get("/api/contents?status=bogus").status_code == 422
    by_idea = client.get(f"/api/contents?idea_id={idea_id}").json()
    assert [row["state"] for row in by_idea] == [cs.PAUSED]

    resumed = client.post(f"/api/contents/{content_id}/resume").json()
    assert resumed["state"] in {cs.APPROVED, cs.ELIGIBLE}


def test_lifecycle_refuses_an_unknown_state():
    with pytest.raises(ValueError, match="unknown content state"):
        lifecycle.filter_state([], "spent")
