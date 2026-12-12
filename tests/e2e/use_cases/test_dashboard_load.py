"""Use-case: dashboard loads, version line, health badges and connection roster.

Catches regressions in: route serving (HTML at /), static JS mount,
/api/health wiring, the INC-19 payload keys, and the derived connection dots.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_dashboard_loads_with_health_and_connections(
    page: Page, dashboard_base_url: str
) -> None:
    page.goto(f"{dashboard_base_url}/")

    expect(page).to_have_title("Autonomedia Control Dashboard")
    expect(
        page.get_by_role("heading", name="Autonomedia Control Dashboard")
    ).to_be_visible()

    version = page.get_by_role("status", name="Version")
    expect(version).to_have_text(
        re.compile(r"^version \d+\.\d+\.\d+ · (INC-\d+|unknown)$")
    )

    health_region = page.get_by_role(
        "region", name="System health component status"
    )
    expect(health_region).to_be_visible()
    expect(health_region).to_contain_text(re.compile(r"db: (ok|missing|unknown)"))
    expect(health_region).to_contain_text(
        re.compile(r"runtime: (ok|missing|unknown)")
    )
    expect(health_region).to_contain_text("tests: ok")
    expect(health_region).to_contain_text("src: ok")

    roster = page.get_by_role("region", name="Platform roster")
    expect(roster).to_be_visible()
    expect(roster.locator(".connection")).to_have_count(6)
    expect(roster.locator(".dot")).to_have_count(6)
    for platform in (
        "linkedin",
        "mastodon",
        "x",
        "threads",
        "bluesky",
        "facebook_pages",
    ):
        expect(roster).to_contain_text(f"{platform}:")
