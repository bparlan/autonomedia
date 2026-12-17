"""Use-case: the Timeline (P5.4) shows the past and the forecast side by side.

The E2E server has no sessions, so the forecast is empty and says why.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_the_timeline_shows_past_and_forecast(page: Page, dashboard_base_url: str):
    page.goto(f"{dashboard_base_url}/")
    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Timeline", exact=True
    ).click()
    view = page.get_by_role("region", name="Timeline view")

    expect(view.get_by_role("status")).to_contain_text("forecast for the next 7")
    expect(view.get_by_role("region", name="Past events")).to_be_visible()
    forecast = view.get_by_role("region", name="Forecast")
    expect(forecast).to_contain_text("Now ·")
    expect(forecast).to_contain_text("Nothing would post")
    expect(view).to_contain_text("Forecast assumes the app runs throughout")

    view.get_by_label("Span").select_option("14")
    expect(view.get_by_role("status")).to_contain_text("forecast for the next 14")
