"""Unit tests for the publish preflight gates and the publish transaction.

Publishing is the one irreversible action. ``check_publish_ready`` must reject
every unsafe state with the right 4xx before anything launches, and the
claim/attempt helpers must make a second publish impossible while recording
exactly one attempt row.
"""

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from autonomedia.core.database import (
    approve_idea,
    claim_idea_for_publish,
    close_connection,
    finish_publish_attempt,
    get_idea,
    get_pool,
    get_post_history,
    get_ready_ideas,
    init_db,
    latest_content,
    release_claim,
    save_content,
    start_publish_attempt,
    store_idea,
    update_idea_status,
)
from autonomedia.core.status import (
    ATTEMPTING,
    NEEDS_REVIEW,
    PENDING_REWRITE,
    PUBLISHED,
    PUBLISHING,
    READY_TO_POST,
)
from autonomedia.publish import (
    PublishConflict,
    PublishDisabled,
    PublishNotFound,
    PublishRateLimited,
    check_publish_ready,
)


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Run every query against a throwaway database file."""
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "publish.db"))
    monkeypatch.setenv("PUBLISH_ENABLED", "true")
    monkeypatch.setenv("PUBLISH_MIN_INTERVAL_SECONDS", "0")
    init_db()
    try:
        yield
    finally:
        close_connection()


def make_ready_idea(
    *,
    platforms: tuple[str, ...] = ("mastodon",),
    approved_platform: str = "mastodon",
    draft: str | None = "Draft body.",
) -> str:
    """Store an approved idea with one stored draft on ``approved_platform``."""
    idea_id = store_idea("topic", "Base content.", list(platforms))
    if draft is not None:
        save_content(idea_id, approved_platform, draft)
    approve_idea(idea_id, approved_platform)
    return idea_id


# --- Preflight gates --------------------------------------------------------


@pytest.mark.parametrize("value", [None, "false", "0"])
def test_disabled_kill_switch_rejects_even_a_publishable_idea(
    db, monkeypatch, value: str | None
) -> None:
    idea_id = make_ready_idea()
    if value is None:
        monkeypatch.delenv("PUBLISH_ENABLED", raising=False)
    else:
        monkeypatch.setenv("PUBLISH_ENABLED", value)

    with pytest.raises(PublishDisabled) as exc:
        check_publish_ready(idea_id, "mastodon")

    assert exc.value.status_code == 409


def test_missing_idea_is_not_found(db) -> None:
    with pytest.raises(PublishNotFound) as exc:
        check_publish_ready("does-not-exist", "mastodon")

    assert exc.value.status_code == 404


def test_idea_not_in_ready_to_post_is_a_conflict(db) -> None:
    idea_id = make_ready_idea()
    update_idea_status(idea_id, PENDING_REWRITE)

    with pytest.raises(PublishConflict) as exc:
        check_publish_ready(idea_id, "mastodon")

    assert exc.value.status_code == 409


def test_ready_idea_without_approval_is_a_conflict(db) -> None:
    idea_id = store_idea("topic", "Base content.", ["mastodon"])
    update_idea_status(idea_id, READY_TO_POST)
    save_content(idea_id, "mastodon", "Draft body.")

    with pytest.raises(PublishConflict) as exc:
        check_publish_ready(idea_id, "mastodon")

    assert exc.value.status_code == 409


def test_platform_not_targeted_by_idea_is_a_conflict(db) -> None:
    idea_id = make_ready_idea(platforms=("linkedin",), approved_platform="linkedin")

    with pytest.raises(PublishConflict) as exc:
        check_publish_ready(idea_id, "mastodon")

    assert exc.value.status_code == 409


def test_platform_without_a_stored_draft_is_a_conflict(db) -> None:
    idea_id = make_ready_idea(draft=None)

    with pytest.raises(PublishConflict) as exc:
        check_publish_ready(idea_id, "mastodon")

    assert exc.value.status_code == 409


def test_whitespace_only_draft_is_a_conflict(db) -> None:
    idea_id = make_ready_idea(draft="   \n\t  ")

    with pytest.raises(PublishConflict) as exc:
        check_publish_ready(idea_id, "mastodon")

    assert exc.value.status_code == 409


def test_already_published_draft_is_a_conflict(db) -> None:
    idea_id = make_ready_idea()
    draft = latest_content(idea_id, "mastodon")
    claim_idea_for_publish(idea_id)
    attempt_id = start_publish_attempt(idea_id, "mastodon", draft["id"])
    finish_publish_attempt(
        attempt_id, idea_id, PUBLISHED, url="http://localhost/@operator/42"
    )
    # Bypass the status gate so the duplicate-row gate is what rejects.
    update_idea_status(idea_id, READY_TO_POST)

    with pytest.raises(PublishConflict) as exc:
        check_publish_ready(idea_id, "mastodon")

    assert exc.value.status_code == 409
    assert "already published" in str(exc.value)


def test_recent_attempt_inside_rate_window_is_rate_limited(db, monkeypatch) -> None:
    idea_id = make_ready_idea()
    draft = latest_content(idea_id, "mastodon")
    assert claim_idea_for_publish(idea_id)
    attempt_id = start_publish_attempt(idea_id, "mastodon", draft["id"])
    finish_publish_attempt(attempt_id, idea_id, NEEDS_REVIEW)
    update_idea_status(idea_id, READY_TO_POST)
    monkeypatch.setenv("PUBLISH_MIN_INTERVAL_SECONDS", "3600")

    with pytest.raises(PublishRateLimited) as exc:
        check_publish_ready(idea_id, "mastodon")

    assert exc.value.status_code == 429


def test_attempt_older_than_rate_window_passes(db, monkeypatch) -> None:
    idea_id = make_ready_idea()
    draft = latest_content(idea_id, "mastodon")
    assert claim_idea_for_publish(idea_id)
    attempt_id = start_publish_attempt(idea_id, "mastodon", draft["id"])
    finish_publish_attempt(attempt_id, idea_id, NEEDS_REVIEW)
    update_idea_status(idea_id, READY_TO_POST)
    old = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    conn = get_pool()
    conn.execute(
        "UPDATE post_history SET created_at = ? WHERE id = ?", (old, attempt_id)
    )
    conn.commit()
    monkeypatch.setenv("PUBLISH_MIN_INTERVAL_SECONDS", "60")

    idea, ready_draft = check_publish_ready(idea_id, "mastodon")

    assert idea["id"] == idea_id
    assert ready_draft["body"] == draft["body"]


def test_editing_a_stored_draft_revokes_approval_until_reapproved(db) -> None:
    idea_id = make_ready_idea()
    save_content(idea_id, "mastodon", "Operator-edited final body.")

    with pytest.raises(PublishConflict, match="not approved"):
        check_publish_ready(idea_id, "mastodon")
    assert get_idea(idea_id)["status"] == PENDING_REWRITE

    approve_idea(idea_id, "mastodon")

    idea, draft = check_publish_ready(idea_id, "mastodon")

    assert idea["id"] == idea_id
    assert draft["body"] == "Operator-edited final body."


def test_creating_the_first_draft_keeps_approval(db) -> None:
    idea_id = store_idea("topic", "Base content.", ["mastodon"])
    approve_idea(idea_id, "mastodon")
    save_content(idea_id, "mastodon", "First rendered draft.")

    idea, draft = check_publish_ready(idea_id, "mastodon")

    assert idea["status"] == READY_TO_POST
    assert draft["body"] == "First rendered draft."


# --- Publish transaction helpers -------------------------------------------


def test_claim_moves_idea_to_publishing_exactly_once(db) -> None:
    idea_id = make_ready_idea()

    assert claim_idea_for_publish(idea_id) is True
    assert get_idea(idea_id)["status"] == PUBLISHING
    assert claim_idea_for_publish(idea_id) is False


def test_claim_requires_approval(db) -> None:
    idea_id = store_idea("topic", "Base content.", ["mastodon"])
    update_idea_status(idea_id, READY_TO_POST)
    save_content(idea_id, "mastodon", "Draft body.")

    assert claim_idea_for_publish(idea_id) is False
    assert get_idea(idea_id)["status"] == READY_TO_POST


def test_claim_rejects_an_idea_that_is_not_ready(db) -> None:
    idea_id = make_ready_idea()
    update_idea_status(idea_id, PENDING_REWRITE)

    assert claim_idea_for_publish(idea_id) is False
    assert get_idea(idea_id)["status"] == PENDING_REWRITE


def test_start_attempt_records_attempting_before_finishing_as_needs_review(
    db,
) -> None:
    idea_id = make_ready_idea()
    draft = latest_content(idea_id, "mastodon")
    assert claim_idea_for_publish(idea_id)

    attempt_id = start_publish_attempt(idea_id, "mastodon", draft["id"])

    row = get_post_history(idea_id)[0]
    assert row["id"] == attempt_id
    assert row["status"] == ATTEMPTING
    assert row["content_id"] == draft["id"]

    finish_publish_attempt(attempt_id, idea_id, NEEDS_REVIEW, error="ambiguous")

    row = get_post_history(idea_id)[0]
    assert row["status"] == NEEDS_REVIEW
    assert row["error_log"] == "ambiguous"
    idea = get_idea(idea_id)
    assert idea["status"] == NEEDS_REVIEW
    # A publish attempt must never consume the compose retry budget.
    assert idea["attempt_count"] == 0


def test_finish_as_published_closes_the_idea_and_resets_attempt_count(db) -> None:
    idea_id = make_ready_idea()
    draft = latest_content(idea_id, "mastodon")
    conn = get_pool()
    conn.execute("UPDATE ideas SET attempt_count = 2 WHERE id = ?", (idea_id,))
    conn.commit()
    assert claim_idea_for_publish(idea_id)
    attempt_id = start_publish_attempt(idea_id, "mastodon", draft["id"])

    finish_publish_attempt(
        attempt_id,
        idea_id,
        PUBLISHED,
        url="http://localhost/@operator/42",
        observed_text=draft["body"],
        evidence_path="/tmp/evidence.png",
    )

    row = get_post_history(idea_id)[0]
    assert row["status"] == PUBLISHED
    assert row["published_url"] == "http://localhost/@operator/42"
    idea = get_idea(idea_id)
    assert idea["status"] == PUBLISHED
    assert idea["attempt_count"] == 0
    assert get_ready_ideas() == []


def test_release_claim_returns_only_a_publishing_idea_to_ready(db) -> None:
    idea_id = make_ready_idea()
    assert claim_idea_for_publish(idea_id)

    release_claim(idea_id, READY_TO_POST)

    assert get_idea(idea_id)["status"] == READY_TO_POST


def test_release_claim_never_reopens_a_closed_idea(db) -> None:
    idea_id = make_ready_idea()
    draft = latest_content(idea_id, "mastodon")
    assert claim_idea_for_publish(idea_id)
    attempt_id = start_publish_attempt(idea_id, "mastodon", draft["id"])
    finish_publish_attempt(attempt_id, idea_id, PUBLISHED)

    release_claim(idea_id, READY_TO_POST)

    assert get_idea(idea_id)["status"] == PUBLISHED


def test_partial_index_rejects_a_second_published_row(db) -> None:
    idea_id = make_ready_idea()
    draft = latest_content(idea_id, "mastodon")
    assert claim_idea_for_publish(idea_id)
    attempt_id = start_publish_attempt(idea_id, "mastodon", draft["id"])
    finish_publish_attempt(attempt_id, idea_id, PUBLISHED)

    conn = get_pool()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO post_history (idea_id, platform, status) VALUES (?, ?, ?)",
            (idea_id, "mastodon", PUBLISHED),
        )


def test_init_db_is_idempotent_with_existing_published_rows(db) -> None:
    idea_id = make_ready_idea()
    conn = get_pool()
    conn.execute(
        "UPDATE ideas SET status = ? WHERE id = ?", (PUBLISHED, idea_id)
    )
    conn.execute(
        "INSERT INTO post_history (idea_id, platform, status, published_url) "
        "VALUES (?, ?, ?, ?)",
        (idea_id, "mastodon", PUBLISHED, "http://localhost/@operator/42"),
    )
    conn.commit()

    init_db()

    assert get_idea(idea_id)["status"] == PUBLISHED
    history = get_post_history(idea_id)
    assert len(history) == 1
    assert history[0]["status"] == PUBLISHED
