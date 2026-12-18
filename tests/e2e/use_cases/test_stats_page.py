"""Use-case: the Stats page shows per-platform numbers and posts per day."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_stats_page_renders_every_section(page: Page, dashboard_base_url: str) -> None:
    page.goto(f"{dashboard_base_url}/")
    nav = page.get_by_role("navigation", name="Main navigation")
    nav.get_by_role("button", name="Stats", exact=True).click()

    view = page.get_by_role("region", name="Stats view")
    expect(view).to_be_visible()
    expect(view.get_by_role("status")).to_have_text(re.compile(r"^Last 30 days \("))

    platforms = view.get_by_role("table", name="Platform statistics")
    expect(platforms.locator("tbody tr")).to_have_count(8)
    expect(
        platforms.get_by_role("rowheader", name=re.compile("^Mastodon"))
    ).to_be_visible()

    expect(view.get_by_role("table", name="Recurring overdue")).to_be_visible()
    daily = view.get_by_role("table", name="Posts per day")
    expect(daily.locator("tbody tr")).to_have_count(30)

    view.get_by_label("Window").select_option("7")
    expect(view.get_by_role("status")).to_have_text(re.compile(r"^Last 7 days \("))
    expect(daily.locator("tbody tr")).to_have_count(7)
