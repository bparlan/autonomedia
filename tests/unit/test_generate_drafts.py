"""Draft generation: one row per idea/platform, reruns add nothing."""

from __future__ import annotations

import pytest

from autonomedia.ai.freellmapi import RewriteError
from autonomedia.content import drafts
from autonomedia.content.generate import generate_drafts
from autonomedia.core import database
from autonomedia.core.database import (
    get_idea,
    latest_content,
    store_idea,
    upsert_imported_idea,
)

ALL_PLATFORMS = [
    "mastodon",
    "linkedin",
    "x",
    "bluesky",
    "threads",
    "facebook_pages",
]


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "library.db"))
    database.close_connection()
    database.init_db()
    yield tmp_path
    database.close_connection()


@pytest.mark.asyncio
async def test_generation_covers_every_platform_once(library):
    idea_id = store_idea("Topic", "A short body.", ALL_PLATFORMS)

    report = await generate_drafts()

    assert report == {
        "ideas": 1,
        "created": 6,
        "skipped": 0,
        "needs_review": 0,
        "failed": 0,
    }
    for platform in ALL_PLATFORMS:
        draft = latest_content(idea_id, platform)
        assert draft is not None
        assert draft["body"].strip()
    raw = latest_content(idea_id, "threads")
    assert raw is not None
    assert raw["body"] == "A short body."

    again = await generate_drafts()
    assert again["created"] == 0
    assert again["skipped"] == 6


@pytest.mark.asyncio
async def test_bare_url_row_gets_a_one_line_draft(library):
    upsert_imported_idea(
        "bare-1",
        "A resource",
        "",
        ["threads"],
        idea_type="RefLink",
        batch_id="b",
        link_url="https://example.com/resource",
    )

    report = await generate_drafts()

    assert report["created"] == 1
    draft = latest_content("bare-1", "threads")
    assert draft is not None
    assert "A resource" in draft["body"]
    assert "https://example.com/resource" in draft["body"]


@pytest.mark.asyncio
async def test_generation_stores_the_resolved_brand_handle_not_the_token(library):
    database.create_brand("acme")
    database.set_brand_handle("acme", "mastodon", "@acme@mastodon.social")
    idea_id = store_idea("Topic", "Hi {{brand:acme}}", ["mastodon"])

    report = await generate_drafts()

    assert report["created"] == 1
    draft = latest_content(idea_id, "mastodon")
    assert draft is not None
    assert "@acme@mastodon.social" in draft["body"]
    assert "{{brand:acme}}" not in draft["body"]


@pytest.mark.asyncio
async def test_idea_without_body_or_link_is_sent_to_review(library):
    idea_id = store_idea("Topic", "", ["threads"])

    report = await generate_drafts()

    assert report["created"] == 0
    assert report["needs_review"] == 1
    assert latest_content(idea_id, "threads") is None
    idea = get_idea(idea_id)
    assert idea is not None
    assert idea["status"] == "needs_review"


@pytest.mark.asyncio
async def test_rewrite_failure_marks_the_idea_for_review(library, monkeypatch):
    idea_id = store_idea("Topic", "Body.", ["mastodon"])

    async def fail(*args, **kwargs):
        raise RewriteError("gateway down")

    monkeypatch.setattr(drafts, "rewrite_for_platform", fail)

    report = await generate_drafts()

    assert report["failed"] == 1
    assert latest_content(idea_id, "mastodon") is None
    idea = get_idea(idea_id)
    assert idea is not None
    assert idea["status"] == "needs_review"


@pytest.mark.asyncio
async def test_dry_run_counts_without_writing(library):
    store_idea("Topic", "Body.", ["mastodon", "x"])

    report = await generate_drafts(dry_run=True)

    assert report["created"] == 2
    assert database.list_contents() == []
