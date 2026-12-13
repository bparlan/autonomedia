"""Use-case: client-side validation blocks empty submissions.

create-idea with a blank topic must alert and must NOT call /api/ideas.
Guards the JS guard clause and its wiring to the button.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

pytestmark = pytest.mark.e2e


def test_create_idea_requires_topic_and_content(
    page: Page, dashboard_base_url: str
) -> None:
    page.goto(f"{dashboard_base_url}/")

    create_requests: list[str] = []
    page.on(
        "request",
        lambda req: (
            create_requests.append(req.url)
            if req.method == "POST"
            and req.url.split("?")[0].endswith("/api/ideas")
            else None
        ),
    )
    alert_messages: list[str] = []
    page.on("dialog", lambda dialog: alert_messages.append(dialog.message)
            or dialog.dismiss())

    create_region = page.get_by_role("region", name="Create idea form")
    # Topic left empty; content filled.
    create_region.get_by_label("Content", exact=True).fill("Some content")
    create_region.get_by_role("button", name="Create Idea button").click()

    assert alert_messages == ["Please enter topic and content"]
    assert create_requests == [], (
        f"POST /api/ideas fired despite empty topic: {create_requests}"
    )
