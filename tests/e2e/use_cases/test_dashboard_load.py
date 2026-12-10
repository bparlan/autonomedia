"""Use-case: dashboard loads and health badges render.

Catches regressions in: route serving (HTML at /), static JS mount,
/api/health wiring, and health-grid DOM population.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_dashboard_loads_with_health(page: Page, dashboard_base_url: str) -> None:
    page.goto(f"{dashboard_base_url}/")

    expect(page).to_have_title("Autonomedia Control Dashboard")
    expect(
        page.get_by_role("heading", name="Autonomedia Control Dashboard")
    ).to_be_visible()

    health_region = page.get_by_role(
        "region", name="System health component status"
    )
    expect(health_region).to_be_visible()
    expect(health_region).to_contain_text("database: healthy")
    expect(health_region).to_contain_text("runtime: healthy")
