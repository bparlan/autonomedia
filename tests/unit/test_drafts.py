"""Contract tests for the shared first-draft path in ``content.drafts``.

The bulk generator and the preview endpoint both store through ``ensure_draft``,
so the source text it seeds and its refusal to store a blank body are the one
rule that keeps empty drafts and unstyled seeds out of the contents table.
"""

from __future__ import annotations

import pytest

from autonomedia.content.drafts import ensure_draft
from autonomedia.core import database
from autonomedia.core.database import get_idea, upsert_imported_idea


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "drafts.db"))
    database.close_connection()
    database.init_db()
    yield
    database.close_connection()


async def test_whitespace_base_content_falls_back_to_topic_and_link(db):
    upsert_imported_idea(
        "bare-1",
        "A resource",
        "   \n",
        ["threads"],
        idea_type="RefLink",
        batch_id="b",
        link_url="https://example.com/resource",
    )
    idea = get_idea("bare-1")
    assert idea is not None

    draft = await ensure_draft(idea, "threads")

    assert "A resource" in draft["body"]
    assert "https://example.com/resource" in draft["body"]


async def test_idea_without_body_or_link_raises_and_stores_nothing(db):
    idea_id = database.store_idea("Topic", "", ["threads"])
    idea = get_idea(idea_id)
    assert idea is not None

    with pytest.raises(ValueError, match="draft body is empty"):
        await ensure_draft(idea, "threads")

    assert database.get_contents(idea_id) == []
