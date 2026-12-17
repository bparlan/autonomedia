"""Use-case: the Review view (P4.3) with its keys.

Two drafts of one idea wait, each with its checks. j focuses the first,
r rejects it, the focus stays in place on the next one, a approves it, and
the queue is empty. Approve all passing is tried on a second idea.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def _idea(page: Page, base: str, topic: str, platforms: list[str]) -> str:
    idea_id = page.request.post(
        f"{base}/api/ideas",
        data={"topic": topic, "content": "A body.", "platforms": platforms},
    ).json()["idea_id"]
    for platform in platforms:
        page.request.post(f"{base}/api/ideas/{idea_id}/platforms/{platform}/draft")
    return idea_id


def _open_review(page: Page, base: str):
    page.goto(f"{base}/")
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Review", exact=True
    ).click()
    return page.get_by_role("region", name="Review view")


def test_keys_reject_and_approve_drafts_in_turn(page: Page, dashboard_base_url: str):
    topic = "E2E review keys"
    _idea(page, dashboard_base_url, topic, ["bluesky", "mastodon"])
    view = _open_review(page, dashboard_base_url)
    drafts = view.get_by_role("region", name=f"Drafts for {topic}").locator(
        ".review-card"
    )
    expect(drafts).to_have_count(2)
    expect(drafts.first).to_contain_text("brands")  # checks are shown

    # Other tests leave drafts in the queue: start from this idea's first card.
    drafts.first.focus()
    page.keyboard.press("j")
    expect(drafts.nth(1)).to_be_focused()
    page.keyboard.press("k")
    expect(drafts.first).to_be_focused()
    page.keyboard.press("r")
    expect(drafts).to_have_count(1)
    expect(drafts.first).to_be_focused()
    page.keyboard.press("a")
    expect(view.get_by_role("region", name=f"Drafts for {topic}")).to_have_count(0)

    listed = page.request.get(f"{dashboard_base_url}/api/contents?q={topic}").json()
    states = {row["state"] for row in listed}
    # The rejected draft is kept as archived; the other is approved (or eligible).
    assert states in ({"archived", "approved"}, {"archived", "eligible"})


def test_approve_all_passing_for_one_idea(page: Page, dashboard_base_url: str):
    topic = "E2E review bulk"
    _idea(page, dashboard_base_url, topic, ["bluesky", "mastodon"])
    view = _open_review(page, dashboard_base_url)

    view.get_by_role("button", name=f"Approve all passing drafts for {topic}").click()

    expect(view.get_by_role("status")).to_contain_text(
        f"Approved 2 draft(s) of {topic}"
    )
    expect(view.get_by_role("region", name=f"Drafts for {topic}")).to_have_count(0)
