"""Playwright use-case (E2E) tests for the Autonomedia dashboard.

These tests drive a real Chromium browser against a self-contained
FastAPI server (see conftest.py) and exercise user journeys end-to-end:
dashboard load -> create idea -> preview rewrites. They exist to catch
cross-feature regressions that unit tests cannot see — e.g. a broken
static mount, a JS wiring mistake, or an API shape change.

Run with:  just test-e2e   (or: uv run pytest tests/e2e/use_cases)
Locators are accessibility-first (get_by_role / get_by_label) so the
suite doubles as an accessibility check.
"""
