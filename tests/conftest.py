"""Shared test environment.

Tests pin the stored-draft contract, not a model's output, so the rewrite kill
switch is forced off unless a test overrides it.
"""

import logging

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
def _isolated_log_file(tmp_path, monkeypatch):
    # An entry point under test (``web.main.main``) installs the runtime log
    # file; it must land in tmp, and its handler must not outlive the test.
    monkeypatch.setenv("AUTONOMEDIA_LOG_FILE", str(tmp_path / "autonomedia.jsonl"))
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    yield
    for handler in root.handlers:
        if handler not in saved_handlers:
            handler.close()
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)


@pytest.fixture(autouse=True)
def _first_posts_confirmed(request, monkeypatch):
    # The P2.4 gate blocks automatic publishing until an operator confirms a
    # supervised first post. Scheduler tests predate it and test other rules,
    # so every platform counts as confirmed unless a test opts into the gate
    # with ``@pytest.mark.first_post_gate``.
    if request.node.get_closest_marker("first_post_gate"):
        return
    from autonomedia.core import first_post
    from autonomedia.core.config import PLATFORMS

    monkeypatch.setattr(first_post, "confirmed_platforms", lambda: set(PLATFORMS))


@pytest.fixture(autouse=True)
def _any_time(monkeypatch):
    # Posting windows (P5.1) depend on the clock; tests that are not about them
    # must not pass or fail by the hour they run. Window tests set their own.
    monkeypatch.setenv("POSTING_WINDOWS", "any")


@pytest.fixture(autouse=True)
def _template_drafts_only(monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_LLM", "off")


@pytest.fixture(autouse=True)
def _testclient_host(monkeypatch):
    # TestClient sends ``Host: testserver``; the request guard serves loopback
    # names only. test_request_guard.py clears this to test the real allowlist.
    monkeypatch.setenv("AUTONOMEDIA_ALLOWED_HOSTS", "testserver")
