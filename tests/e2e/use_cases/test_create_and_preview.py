"""Use-case: create idea, then generate its first stored drafts.

The cross-feature journey: form -> POST /api/ideas -> idea_id auto-fill ->
POST /api/ideas/{id}/preview -> per-platform rewrite generation. A break in any
link (JS wiring, API shape, DB round-trip, rewrite generation) fails here.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_create_idea_then_preview_rewrites(
    page: Page, dashboard_base_url: str
) -> None:
    page.goto(f"{dashboard_base_url}/")
    page.get_by_role("button", name="New idea", exact=True).click()

    create_region = page.get_by_role("region", name="Create idea form")
    expect(create_region).to_be_visible()
    create_region.get_by_label("Topic", exact=True).fill("E2E Launch Topic")
    create_region.get_by_label("Content", exact=True).fill(
        "Shipping a new dashboard for creators."
    )
    create_region.get_by_role("checkbox", name="Mastodon", exact=True).check()

    with page.expect_response("**/api/ideas") as response_info:
        create_region.get_by_role("button", name="Create Idea button").click()
    assert response_info.value.ok

    create_output = page.get_by_role("log", name="Create Output")
    expect(create_output).to_contain_text('"status": "pending_rewrite"')
    expect(create_output).to_contain_text('"idea_id"')

    preview_region = page.get_by_role("region", name="Generate drafts form")
    expect(preview_region).to_be_visible()
    expect(preview_region.get_by_label("Idea ID", exact=True)).to_have_value(
        re.compile(r"^.+$")
    )

    with page.expect_response("**/api/ideas/*/preview") as post_response_info:
        preview_region.get_by_role(
            "button", name="Generate drafts button"
        ).click()
    assert post_response_info.value.ok

    preview_output = page.get_by_role("log", name="Preview Output")
    expect(preview_output).to_contain_text("Drafts generated for idea")
    expect(preview_output).to_contain_text("stored locally")
    expect(preview_output).to_contain_text("nothing posted online")
    expect(preview_output).to_contain_text("mastodon")
