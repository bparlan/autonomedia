"""Brand usage: typed handles, their conversion to tokens, and needed handles."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from autonomedia.content import brand_usage
from autonomedia.core import events
from autonomedia.core.database import (
    archive_idea,
    create_brand,
    get_idea,
    init_db,
    latest_content,
    save_content,
    set_brand_handle,
    store_idea,
)
from autonomedia.web.app import app


@pytest.fixture(autouse=True)
def _db():
    init_db()
    create_brand("bariadao", "BariaDAO", None)
    set_brand_handle("bariadao", "x", "@BariaDAO")
    create_brand("me", "Me Myself", None)
    set_brand_handle("me", "mastodon", "@siyah@mastodon.social")
    set_brand_handle("me", "bluesky", "me.bsky.social")


@pytest.fixture
def client():
    return TestClient(app)


def _hits(text: str) -> list[tuple[str, str | None]]:
    aliases = brand_usage.current_aliases()
    return [
        (hit["mention"], hit["brand_key"])
        for hit in brand_usage.mentions(text, aliases)
    ]


def test_mentions_match_key_display_name_and_handles():
    assert _hits("Hi @bariadao and @MeMyself and @siyah and @me.bsky.social") == [
        ("@bariadao", "bariadao"),
        ("@MeMyself", "me"),
        ("@siyah", "me"),
        ("@me.bsky.social", "me"),
    ]


def test_mentions_keep_full_fediverse_handles_and_skip_mail_urls_and_full_stops():
    assert _hits("Ping @siyah@mastodon.social.") == [("@siyah@mastodon.social", "me")]
    assert _hits("mail me@example.com or see https://x.com/@BariaDAO") == []
    assert _hits("Thanks @BariaDAO.") == [("@BariaDAO", "bariadao")]


def test_an_unknown_mention_has_no_brand():
    assert _hits("Hello @stranger") == [("@stranger", None)]


def test_convert_text_replaces_only_matched_mentions():
    text, converted = brand_usage.convert_text(
        "@BariaDAO meets @stranger and @siyah@mastodon.social",
        brand_usage.current_aliases(),
    )

    assert text == "{{brand:bariadao}} meets @stranger and {{brand:me}}"
    assert [row["brand_key"] for row in converted] == ["bariadao", "me"]


def test_usage_reports_tokens_typed_needs_and_untracked():
    typed = store_idea("Typed", "Join @BariaDAO and @stranger", ["x", "mastodon"])
    token = store_idea("Token", "Join {{brand:bariadao}}", ["mastodon", "linkedin"])
    archived = store_idea("Old", "@BariaDAO", ["threads"])
    archive_idea(archived)

    report = brand_usage.usage()

    baria = next(row for row in report["brands"] if row["key"] == "bariadao")
    assert baria["token_ideas"] == [token]
    assert [row["idea_id"] for row in baria["typed_ideas"]] == [typed]
    assert baria["typed_ideas"][0]["mentions"] == ["@BariaDAO"]
    # x has a handle; mastodon is needed by both ideas, linkedin by one.
    assert baria["needed_handles"] == [
        {"platform": "mastodon", "ideas": 2},
        {"platform": "linkedin", "ideas": 1},
    ]
    assert report["fill_first"][0] == {
        "key": "bariadao",
        "display_name": "BariaDAO",
        "platform": "mastodon",
        "ideas": 2,
    }
    assert report["untracked"] == [
        {"mention": "@stranger", "ideas": [{"idea_id": typed, "topic": "Typed"}]}
    ]
    assert report["typed_ideas"] == 1


def test_usage_endpoint(client):
    store_idea("Typed", "Join @BariaDAO", ["x"])

    body = client.get("/api/brands/usage").json()

    assert body["typed_ideas"] == 1
    assert {row["key"] for row in body["brands"]} == {"bariadao", "me"}


def test_idea_list_carries_typed_brands(client):
    idea_id = store_idea("Typed", "Join @BariaDAO", ["x"])

    ideas = client.get("/api/ideas?limit=50").json()

    (idea,) = [row for row in ideas if row["id"] == idea_id]
    assert idea["typed_brands"] == [{"mention": "@BariaDAO", "brand_key": "bariadao"}]


def test_brand_tokens_route_converts_and_keeps_drafts(client):
    idea_id = store_idea("Typed", "Join @BariaDAO now", ["x", "mastodon"])
    content_id = save_content(idea_id, "mastodon", "Join @BariaDAO now")["id"]

    body = client.post(f"/api/ideas/{idea_id}/brand-tokens").json()

    assert body["changed"] == ["base_content"]
    assert body["converted"] == [{"mention": "@BariaDAO", "brand_key": "bariadao"}]
    assert body["drafted"] == ["mastodon"]
    assert get_idea(idea_id)["base_content"] == "Join {{brand:bariadao}} now"
    assert latest_content(idea_id, "mastodon")["id"] == content_id
    assert events.recent(1, kinds=["idea.edited"])[0]["idea_id"] == idea_id


def test_brand_tokens_with_nothing_to_convert_changes_nothing(client):
    idea_id = store_idea("Clean", "Join {{brand:bariadao}}", ["x"])

    body = client.post(f"/api/ideas/{idea_id}/brand-tokens").json()

    assert (body["changed"], body["converted"], body["drafted"]) == ([], [], [])
    assert events.recent(1, kinds=["idea.edited"]) == []


def test_brand_tokens_unknown_idea_is_404(client):
    assert client.post("/api/ideas/nope/brand-tokens").status_code == 404
