"""Use-case: an idea's kind (P3.1) shows on its detail and toggles there.

A new idea is one-shot; "Make recurring" turns it recurring, and the detail
then shows the longest gap it must keep on each platform.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

TOPIC = "E2E idea kind toggle"


def test_the_detail_shows_the_kind_and_makes_it_recurring(
    page: Page, dashboard_base_url: str
) -> None:
    idea_id = page.request.post(
        f"{dashboard_base_url}/api/ideas",
        data={"topic": TOPIC, "content": "A body.", "platforms": ["bluesky"]},
    ).json()["idea_id"]

    page.goto(f"{dashboard_base_url}/")
    page.locator("#ideas-status").select_option("")
    page.get_by_role("button", name="Apply filters").click()
    page.get_by_role("region", name="Ideas list").get_by_role(
        "button", name=f"Toggle details for {TOPIC}", exact=True
    ).click()
    detail = page.locator(f"#idea-detail-{idea_id}")
    expect(detail).to_contain_text("one-shot")

    detail.get_by_role("button", name=f"Make recurring idea {TOPIC}").click()

    detail = page.locator(f"#idea-detail-{idea_id}")
    expect(detail).to_contain_text("recurring: at least every 30 d on each platform")
    expect(
        detail.get_by_role("button", name=f"Make one-shot idea {TOPIC}")
    ).to_be_visible()
    listed = page.request.get(f"{dashboard_base_url}/api/ideas?q={TOPIC}").json()
    ideas = listed["ideas"] if isinstance(listed, dict) else listed
    (stored,) = [idea for idea in ideas if idea["id"] == idea_id]
    assert stored["kind"] == "recurring"


def test_the_new_idea_form_creates_a_recurring_idea_with_its_own_gap(
    page: Page, dashboard_base_url: str
) -> None:
    topic = "E2E recurring from the form"
    page.goto(f"{dashboard_base_url}/")
    page.get_by_role("button", name="New idea", exact=True).click()
    form = page.get_by_role("region", name="Create idea form")
    form.get_by_label("Topic", exact=True).fill(topic)
    form.get_by_label("Content", exact=True).fill("A body.")
    form.get_by_role("checkbox", name="Mastodon", exact=True).check()

    gap = form.get_by_label("Longest gap (days)")
    expect(gap).to_be_disabled()  # one-shot by default
    form.get_by_label("Kind", exact=True).select_option("recurring")
    expect(gap).to_be_enabled()
    gap.fill("14")

    with page.expect_response("**/api/ideas") as response_info:
        form.get_by_role("button", name="Create Idea button").click()
    created = response_info.value.json()
    assert (created["kind"], created["max_gap_days"]) == ("recurring", 14)

    page.locator("#ideas-status").select_option("")
    page.get_by_role("button", name="Apply filters").click()
    page.get_by_role("region", name="Ideas list").get_by_role(
        "button", name=f"Toggle details for {topic}", exact=True
    ).click()
    expect(page.locator(f"#idea-detail-{created['idea_id']}")).to_contain_text(
        "recurring: at least every 14 d on each platform (its own gap)"
    )
