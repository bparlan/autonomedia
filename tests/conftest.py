"""Shared test environment.

Tests pin the stored-draft contract, not a model's output, so the rewrite kill
switch is forced off unless a test overrides it.
"""

import pytest

from autonomedia.core.database import close_connection


@pytest.fixture(autouse=True)
def _isolated_database(tmp_path, monkeypatch):
    # Settings resolve through the database, so a test that never asked for a
    # DB would otherwise read (and could write) the operator's real one.
    # Test-level ``db`` fixtures run after this one and point elsewhere.
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "isolated.db"))
    monkeypatch.delenv("AUTONOMEDIA_SAFE_MODE", raising=False)
    yield
    close_connection()


@pytest.fixture(autouse=True)
def _template_drafts_only(monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_LLM", "off")


@pytest.fixture(autouse=True)
def _testclient_host(monkeypatch):
    # TestClient sends ``Host: testserver``; the request guard serves loopback
    # names only. test_request_guard.py clears this to test the real allowlist.
    monkeypatch.setenv("AUTONOMEDIA_ALLOWED_HOSTS", "testserver")
