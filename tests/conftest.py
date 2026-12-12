"""Shared test environment.

Tests pin the stored-draft contract, not a model's output, so the rewrite kill
switch is forced off unless a test overrides it.
"""

import pytest


@pytest.fixture(autouse=True)
def _template_drafts_only(monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_LLM", "off")
