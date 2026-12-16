"""Use-case: an approved draft in Contents offers Publish now, behind a confirm.

The E2E server has publishing disabled and no sessions, so the test stops at
the confirmation dialog: cancelling it must send nothing.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_an_approved_draft_offers_publish_now_behind_a_confirmation(
    page: Page, dashboard_base_url: str
) -> None:
    created = page.request.post(
        f"{dashboard_base_url}/api/ideas",
        data={
            "topic": "Publish now e2e",
            "content": "A body.",
            "platforms": ["bluesky"],
        },
    ).json()
    idea_id = created["idea_id"]
    page.request.post(
        f"{dashboard_base_url}/api/ideas/{idea_id}/platforms/bluesky/draft"
    )
    page.request.post(f"{dashboard_base_url}/api/ideas/{idea_id}/approve-drafts")

    posted: list[str] = []
    page.on(
        "request",
        lambda req: (
            posted.append(req.url)
            if req.method == "POST" and req.url.endswith("/publish")
            else None
        ),
    )
    page.goto(f"{dashboard_base_url}/")
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Contents", exact=True
    ).click()
    view = page.get_by_role("region", name="Contents view")
    view.get_by_role("textbox", name="Search").fill("Publish now e2e")
    view.get_by_role("button", name="Apply filters", exact=True).click()
    view.get_by_role("row").filter(has_text="Publish now e2e").first.click()

    button = view.get_by_role(
        "button", name=f"Publish the bluesky draft for {idea_id} now"
    )
    expect(button).to_be_visible()
    button.click()

    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Publish to bluesky now?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    assert posted == []
