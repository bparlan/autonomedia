"""P2.3: every browser the runtime opens presents one consistent identity (F11).

* The user agent's Chrome major is the Chromium Playwright actually runs
  (read from Playwright's ``browsers.json``), never a hard-coded number and
  never a value frozen in a profile's ``session.json`` at connect time: the
  client hints (``Sec-CH-UA``) always report the real engine, so any other
  number is a mismatch a platform can see.
* Every launch uses the full Chromium (``channel="chromium"``): the headless
  shell adds a ``HeadlessChrome`` brand to the client hints, so a profile
  checked or published headless looked like a different browser from the one
  that signed in. (``tests/integration/test_browser_identity_live.py`` proves the
  headers with a real browser.)
"""

from __future__ import annotations

import json
import re
import sys

import pytest

from autonomedia.browser import provider as provider_mod
from autonomedia.browser import session as session_mod
from autonomedia.browser.provider import BrowserProvider
from autonomedia.browser.session import fingerprint, write_session

OLD_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


@pytest.fixture(autouse=True)
def _fresh_version_cache():
    session_mod.chromium_major.cache_clear()
    yield
    session_mod.chromium_major.cache_clear()


def _browsers_json(tmp_path, version: str):
    path = tmp_path / "browsers.json"
    path.write_text(
        json.dumps({"browsers": [{"name": "chromium", "browserVersion": version}]}),
        encoding="utf-8",
    )
    return path


def test_the_major_comes_from_playwrights_installed_chromium(tmp_path, monkeypatch):
    monkeypatch.setattr(
        session_mod, "BROWSERS_JSON", _browsers_json(tmp_path, "151.0.7900.12")
    )
    assert session_mod.chromium_major() == 151
    assert "Chrome/151.0.0.0 " in fingerprint()["user_agent"]


def test_a_missing_or_odd_record_falls_back_to_the_known_major(tmp_path, monkeypatch):
    monkeypatch.setattr(session_mod, "BROWSERS_JSON", tmp_path / "absent.json")
    assert session_mod.chromium_major() == session_mod.FALLBACK_CHROMIUM_MAJOR
    session_mod.chromium_major.cache_clear()
    monkeypatch.setattr(session_mod, "BROWSERS_JSON", _browsers_json(tmp_path, "x"))
    assert session_mod.chromium_major() == session_mod.FALLBACK_CHROMIUM_MAJOR


def test_the_installed_record_matches_the_reduced_ua_format():
    """Chrome's reduced UA: only the major is real, the rest is ``.0.0.0``."""
    user_agent = fingerprint()["user_agent"]
    match = re.search(r"Chrome/(\d+)\.0\.0\.0 Safari/537\.36$", user_agent)
    assert match is not None
    assert int(match.group(1)) == session_mod.chromium_major()
    assert "Headless" not in user_agent


@pytest.mark.parametrize(
    ("host", "token"),
    [("darwin", "Macintosh"), ("linux", "X11; Linux"), ("win32", "Windows NT")],
)
def test_the_ua_names_the_host_os(monkeypatch, host, token):
    monkeypatch.setattr(sys, "platform", host)
    assert token in fingerprint()["user_agent"]


def test_a_profile_connected_on_an_old_chrome_gets_the_current_identity(tmp_path):
    profile = tmp_path / "mastodon"
    write_session(profile, "@me")
    stored = json.loads((profile / "session.json").read_text())
    stored.update(user_agent=OLD_UA, viewport={"width": 1280, "height": 800})
    (profile / "session.json").write_text(json.dumps(stored))

    descriptor = BrowserProvider(str(profile))._descriptor()

    assert descriptor == fingerprint()
    assert "Chrome/120" not in descriptor["user_agent"]


def test_an_explicit_identity_still_wins(tmp_path):
    explicit = {
        "user_agent": "Mozilla/5.0 Explicit",
        "viewport": {"width": 900, "height": 600},
    }
    descriptor = BrowserProvider(
        str(tmp_path), user_agent=explicit["user_agent"], viewport=explicit["viewport"]
    )._descriptor()
    assert descriptor == explicit


class _FakePlaywright:
    def __init__(self, calls):
        self.chromium = self
        self.calls = calls

    async def launch_persistent_context(self, **kwargs):
        self.calls.append(kwargs)
        raise RuntimeError("stop after recording the launch")

    async def stop(self):
        return None


@pytest.mark.parametrize("headless", [True, False])
async def test_every_launch_uses_the_full_chromium(tmp_path, monkeypatch, headless):
    calls: list[dict] = []

    class _Starter:
        async def start(self):
            return _FakePlaywright(calls)

    monkeypatch.setattr(provider_mod, "async_playwright", _Starter)

    with pytest.raises(RuntimeError, match="stop after recording"):
        async with BrowserProvider(str(tmp_path / "p"), headless=headless):
            pass

    (launch,) = calls
    assert launch["channel"] == "chromium"
    assert launch["headless"] is headless
    assert launch["user_agent"] == fingerprint()["user_agent"]
    assert launch["viewport"] == fingerprint()["viewport"]
