"""Use-case: left menubar switches between Ideas, Contents, Platforms, Scheduler.

Guards the navigation contract: four sidebar sections, Ideas active by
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


def test_sidebar_exposes_four_sections_with_ideas_active(
    page: Page, dashboard_base_url: str
) -> None:
    page.goto(f"{dashboard_base_url}/")

    nav = _nav(page)
    expect(nav).to_be_visible()
    for name in ("Ideas", "Contents", "Platforms", "Scheduler"):
        expect(nav.get_by_role("button", name=name, exact=True)).to_be_visible()

    expect(nav.get_by_role("button", name="Ideas", exact=True)).to_have_attribute(
        "aria-current", "page"
    )
    expect(_view(page, "Ideas view")).to_be_visible()
    expect(_view(page, "Contents view")).to_be_hidden()
    expect(_view(page, "Platforms view")).to_be_hidden()
    expect(_view(page, "Scheduler view")).to_be_hidden()


def test_contents_section_lists_append_only_drafts(
    page: Page, dashboard_base_url: str
) -> None:
    page.goto(f"{dashboard_base_url}/")

    _nav(page).get_by_role("button", name="Contents", exact=True).click()

    contents_view = _view(page, "Contents view")
    expect(contents_view).to_be_visible()
    expect(_view(page, "Ideas view")).to_be_hidden()
    expect(
        _nav(page).get_by_role("button", name="Contents", exact=True)
    ).to_have_attribute("aria-current", "page")

    expect(contents_view).to_contain_text("Latest draft per idea and platform")
    expect(contents_view).to_contain_text("Spec")
    expect(
        contents_view.get_by_role("button", name="Apply filters", exact=True)
    ).to_be_visible()
    expect(contents_view.get_by_label("Latest only")).to_be_checked()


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
    expect(platforms_view).to_contain_text("session.json")

    cards = platforms_view.locator(".platform-card")
    expect(cards).to_have_count(6)
    for label in (
        "Mastodon",
        "LinkedIn",
        "X (Twitter)",
        "Threads",
        "Bluesky",
        "Facebook Pages",
    ):
        card = cards.filter(has_text=label)
        expect(card).to_have_count(1)
        expect(card.get_by_role("button", name=f"Connect {label}")).to_be_visible()
        expect(card.get_by_role("button", name=f"Refresh {label}")).to_be_visible()
        expect(card.get_by_role("button", name=f"Remove {label}")).to_be_visible()


def test_scheduler_section_shows_runtime_contract(
    page: Page, dashboard_base_url: str
) -> None:
    page.goto(f"{dashboard_base_url}/")

    _nav(page).get_by_role("button", name="Scheduler", exact=True).click()

    scheduler_view = _view(page, "Scheduler view")
    expect(scheduler_view).to_be_visible()
    expect(_view(page, "Ideas view")).to_be_hidden()

    expect(scheduler_view).to_contain_text("60 seconds")
    expect(scheduler_view).to_contain_text("at most one publish per tick")
    expect(scheduler_view).to_contain_text("Approved, unpaused content")
    expect(scheduler_view).to_contain_text("Scheduler is off")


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
