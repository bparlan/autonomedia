"""Use-case: left menubar switches between Ideas, Platforms and Scheduler.

Guards the navigation contract: three sidebar sections, Ideas active by
default, view swapping without a page reload, and the mobile collapse toggle.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def _nav(page: Page):
    return page.get_by_role("navigation", name="Main navigation")


def _view(page: Page, name: str):
    return page.get_by_role("region", name=name)


def test_sidebar_exposes_three_sections_with_ideas_active(
    page: Page, dashboard_base_url: str
) -> None:
    page.goto(f"{dashboard_base_url}/")

    nav = _nav(page)
    expect(nav).to_be_visible()
    for name in ("Ideas", "Platforms", "Scheduler"):
        expect(nav.get_by_role("button", name=name, exact=True)).to_be_visible()

    expect(nav.get_by_role("button", name="Ideas", exact=True)).to_have_attribute(
        "aria-current", "page"
    )
    expect(_view(page, "Ideas view")).to_be_visible()
    expect(_view(page, "Platforms view")).to_be_hidden()
    expect(_view(page, "Scheduler view")).to_be_hidden()


def test_platforms_section_lists_supported_platforms(
    page: Page, dashboard_base_url: str
) -> None:
    page.goto(f"{dashboard_base_url}/")

    _nav(page).get_by_role("button", name="Platforms", exact=True).click()

    platforms_view = _view(page, "Platforms view")
    expect(platforms_view).to_be_visible()
    expect(_view(page, "Ideas view")).to_be_hidden()
    expect(
        _nav(page).get_by_role("button", name="Platforms", exact=True)
    ).to_have_attribute("aria-current", "page")

    expect(platforms_view).to_contain_text("Mastodon")
    expect(platforms_view).to_contain_text("500")
    expect(platforms_view).to_contain_text("LinkedIn")
    expect(platforms_view).to_contain_text("3000")
    expect(platforms_view).to_contain_text("X (Twitter)")
    expect(platforms_view).to_contain_text("280")


def test_scheduler_section_shows_runtime_contract(
    page: Page, dashboard_base_url: str
) -> None:
    page.goto(f"{dashboard_base_url}/")

    _nav(page).get_by_role("button", name="Scheduler", exact=True).click()

    scheduler_view = _view(page, "Scheduler view")
    expect(scheduler_view).to_be_visible()
    expect(_view(page, "Ideas view")).to_be_hidden()

    expect(scheduler_view).to_contain_text("60 seconds")
    expect(scheduler_view).to_contain_text("168 hours")
    expect(scheduler_view).to_contain_text("base content")


def test_sidebar_collapses_on_mobile(page: Page, dashboard_base_url: str) -> None:
    page.set_viewport_size({"width": 375, "height": 667})
    page.goto(f"{dashboard_base_url}/")

    toggle = page.get_by_role("button", name="Toggle navigation menu")
    expect(toggle).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(_nav(page)).to_be_hidden()

    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(_nav(page)).to_be_visible()

    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(_nav(page)).to_be_hidden()
