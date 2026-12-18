"""The env files the app reads, and when an API platform counts as checked."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime

import httpx

from autonomedia import apis
from autonomedia.core import sessions
from autonomedia.core.config import registry
from autonomedia.core.config.settings import documented_names, load_home_env
from autonomedia.core.database import init_db, upsert_connection
from autonomedia.core.sessions import STALE
from autonomedia.core.status import EXPIRED, GREEN


def test_home_env_fills_only_documented_unset_names(tmp_path, monkeypatch):
    home = tmp_path / "home.env"
    home.write_text(
        "BUFFER_API_KEY=from-home\n"
        "PUBLISH_PLATFORMS=x,farcaster\n"
        "OPENAI_API_KEY=not-ours\n"
        "GITHUB_TOKEN=not-ours\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PUBLISH_PLATFORMS", "mastodon")  # already set wins
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    taken = load_home_env(home)

    assert taken == ["BUFFER_API_KEY"]
    assert os.environ["BUFFER_API_KEY"] == "from-home"
    assert os.environ["PUBLISH_PLATFORMS"] == "mastodon"
    assert "OPENAI_API_KEY" not in os.environ
    assert "GITHUB_TOKEN" not in os.environ


def test_documented_names_include_the_api_secrets():
    names = documented_names()
    for name in ("BUFFER_API_KEY", "NEYNAR_SIGNER_UUID", "PUBLISH_PLATFORMS"):
        assert name in names
    assert "GITHUB_TOKEN" not in names


def test_a_missing_home_file_is_fine(tmp_path):
    assert load_home_env(tmp_path / "absent.env") == []


def _x_on_buffer(monkeypatch) -> None:
    init_db()
    monkeypatch.setenv("BUFFER_API_KEY", "k")
    registry.save({"api_platforms": ["x"]})


def test_a_browser_check_before_the_switch_does_not_make_the_api_green(monkeypatch):
    _x_on_buffer(monkeypatch)
    upsert_connection(
        "x", "/tmp/x-profile", status=GREEN, last_check=datetime.now(UTC).isoformat()
    )

    state = sessions.session_state("x")

    assert state["status"] == STALE
    assert state["reason"] == "API credentials not checked yet"


def test_an_api_check_turns_it_green_and_a_refusal_expires_it(monkeypatch):
    _x_on_buffer(monkeypatch)
    channel = {
        "id": "c",
        "name": "me",
        "service": "twitter",
        "isDisconnected": False,
        "isLocked": False,
        "organizationId": "o",
    }

    def ok(request: httpx.Request) -> httpx.Response:
        query = request.read().decode()
        if "organizations" in query:
            data = {"account": {"organizations": [{"id": "o"}]}}
        else:
            data = {"channels": [channel]}
        return httpx.Response(200, json={"data": data})

    asyncio.run(apis.probe("x", transport_override=httpx.MockTransport(ok)))
    green = sessions.session_state("x")
    assert green["status"] == GREEN and green["handle"] == "@me"

    refused = httpx.MockTransport(lambda r: httpx.Response(401, json={}))
    asyncio.run(apis.probe("x", transport_override=refused))
    assert sessions.session_state("x")["status"] == EXPIRED
