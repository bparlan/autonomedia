"""Phase 7: one research run end to end, grounding, brands, the job and the API.

The feeds are canned (a fake getter keyed by URL) and the model is a fake
``ask``: nothing here touches the network or the gateway.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from autonomedia import worker
from autonomedia.core import events, jobs
from autonomedia.core.config import registry
from autonomedia.core.database import create_brand, get_idea, init_db, store_idea
from autonomedia.research import cluster, pipeline, store
from autonomedia.research.sources import Item
from autonomedia.web.app import app

HN = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Audius opens its artist API</title>
<link>https://audius.example.com/api?utm_source=hn</link>
<description>Points: 300 # Comments: 40</description></item>
<item><title>A tiny database in one file</title><link>https://db.example.org/</link>
<description>Points: 120 # Comments: 9</description></item>
</channel></rss>"""

MASTODON_LINKS = json.dumps(
    [
        {
            "url": "https://www.audius.example.com/api",
            "title": "Audius opens its artist API",
            "provider_name": "Example",
            "history": [{"uses": "20", "accounts": "15"}],
        }
    ]
).encode()


def _getter(feeds: dict[str, bytes]):
    async def get(url: str) -> bytes:
        for marker, body in feeds.items():
            if marker in url:
                return body
        raise ConnectionError(f"unreachable: {url}")

    return get


FEEDS = {"hnrss.org": HN, "/trends/links": MASTODON_LINKS, "/trends/tags": b"[]"}


@pytest.fixture(autouse=True)
def _db():
    init_db()
    registry.save({"research_sources": ["hacker_news", "mastodon", "bluesky"]})
    create_brand("audius", "Audius", None)


def _ask_citing(*titles: str):
    """A fake model that makes one topic per title, citing the matching items."""

    async def ask(items):
        topics = []
        for title in titles:
            ids = [
                item["id"] for item in items if title.lower() in item["title"].lower()
            ]
            topics.append(
                {
                    "title": title,
                    "context": "Said by the items.",
                    "tags": ["#Music!"],
                    "items": ids,
                }
            )
        return "```json\n" + json.dumps({"topics": topics}) + "\n```"

    return ask


def _run(ask=None, feeds=FEEDS) -> dict:
    research_run, created = pipeline.queue_run()
    assert created
    asyncio.run(pipeline.run(research_run["id"], get=_getter(feeds), ask=ask))
    detail = store.run_detail(research_run["id"])
    assert detail is not None
    return detail


# --- dedupe ----------------------------------------------------------------------
def test_canonical_url_drops_tracking_www_and_fragment():
    assert pipeline.canonical_url(
        "http://www.Example.com/a/?utm_source=x&id=3#top"
    ) == pipeline.canonical_url("https://example.com/a?id=3")


def test_duplicates_point_at_the_better_signalled_original():
    rows = pipeline.dedupe(
        [
            Item(
                "mastodon", "https://e.com/x?utm_medium=m", "Big news today", signal=5
            ),
            Item("hacker_news", "https://e.com/x", "Big news today", signal=300),
            Item("google_news", "https://g.co/1", "Big news today - The Paper"),
            Item("reddit", "https://o.com/y", "Something else entirely"),
        ]
    )
    assert rows[0]["source"] == "hacker_news" and rows[0]["dup_of"] is None
    assert rows[1]["dup_of"] == 0  # same canonical URL
    assert [row["dup_of"] for row in rows[2:]] == [0, None]  # similar headline


# --- grounding ---------------------------------------------------------------------
def test_a_topic_citing_an_unknown_item_is_dropped():
    topics, dropped = cluster.ground(
        [
            {"title": "Real", "items": [1, "#2"], "tags": ["#a-b", "a_b", "c"]},
            {"title": "Invented", "items": [1, 99]},
            {"title": "Uncited", "items": []},
            "not a topic",
        ],
        {1, 2},
    )
    assert [topic["title"] for topic in topics] == ["Real"]
    assert topics[0]["item_ids"] == [1, 2]
    assert topics[0]["tags"] == ["ab", "a_b", "c"]
    assert dropped == 3


def test_code_grouping_needs_two_items_sharing_words():
    topics = cluster.group_in_code(
        [
            {"id": 1, "title": "Audius opens artist API"},
            {"id": 2, "title": "Artist API from Audius is open"},
            {"id": 3, "title": "Unrelated weather story"},
        ]
    )
    assert [topic["item_ids"] for topic in topics] == [[1, 2]]


# --- the run -----------------------------------------------------------------------
def test_a_run_stores_grounded_topics_with_brands_and_ideas_matched_in_code():
    idea_id = store_idea("Audius drop", "Listen on {{brand:audius}}", ["mastodon"])

    detail = _run(ask=_ask_citing("Audius opens its artist API"))

    assert detail["status"] == store.PARTIAL  # bluesky is unreachable
    assert detail["method"] == cluster.METHOD_MODEL
    stats = detail["source_stats"]
    assert stats["sources"]["bluesky"]["ok"] is False
    assert stats["duplicates"] == 1
    [topic] = detail["topics"]
    assert topic["brand_keys"] == ["audius"]
    assert topic["idea_ids"] == [idea_id]
    assert topic["tags"] == ["Music"]
    assert {item["source"] for item in topic["items"]} == {"hacker_news", "mastodon"}
    assert detail["unclustered"] == 1  # the database story
    kinds = [event["kind"] for event in events.recent(10)]
    assert "research.source_failed" in kinds and "research.finished" in kinds


def test_an_invented_citation_drops_the_topic_and_is_counted():
    async def ask(items):
        return json.dumps({"topics": [{"title": "Made up", "items": [987654]}]})

    detail = _run(ask=ask)
    assert detail["topics"] == []
    assert detail["source_stats"]["dropped_topics"] == 1


def test_a_failing_model_falls_back_to_code_grouping():
    async def ask(items):
        raise TimeoutError("gateway asleep")

    detail = _run(ask=ask)
    assert detail["method"] == cluster.METHOD_CODE
    assert "model failed" in detail["source_stats"]["note"]


def test_research_works_with_the_model_off():
    detail = _run()  # the suite runs with model rewrites off
    assert detail["method"] == cluster.METHOD_CODE
    assert detail["status"] == store.PARTIAL


def test_every_source_failing_fails_the_run():
    detail = _run(feeds={})
    assert detail["status"] == store.FAILED
    assert events.recent(1)[0]["kind"] == "research.failed"


def test_watch_terms_add_ledger_brand_names_once():
    registry.save({"research_terms": "open web, AUDIUS"})
    assert pipeline.watch_terms() == ("open web", "AUDIUS")
    create_brand("bariadao", "BariaDAO", None)
    assert pipeline.watch_terms() == ("open web", "AUDIUS", "BariaDAO")


# --- the job -------------------------------------------------------------------------
def test_one_run_at_a_time_and_its_job_runs_in_the_worker(monkeypatch):
    first, created = pipeline.queue_run()
    again, created_again = pipeline.queue_run()
    assert created and not created_again and again["id"] == first["id"]
    assert [job["key"] for job in jobs.active(pipeline.JOB_KIND)] == [str(first["id"])]

    async def fake_run(run_id, **_):
        store.start_run(run_id)
        store.finish_run(
            run_id, status=store.DONE, method="code", source_stats={}, topics=[]
        )
        return {"run_id": run_id}

    monkeypatch.setattr(pipeline, "run", fake_run)
    monkeypatch.setattr(worker, "KINDS", {pipeline.JOB_KIND: worker.KINDS["research"]})
    assert asyncio.run(worker.run_cycle()) == 1
    assert store.get_run(first["id"])["status"] == store.DONE
    assert jobs.active(pipeline.JOB_KIND) == []


def test_a_run_cut_off_by_a_crash_is_queued_again():
    research_run, _ = pipeline.queue_run()
    store.start_run(research_run["id"])
    assert pipeline.recover_interrupted() == 1
    assert store.get_run(research_run["id"])["status"] == store.QUEUED


# --- settings ------------------------------------------------------------------------
def test_research_settings_validate_sources_and_lists():
    with pytest.raises(registry.SettingsError, match="unknown: twitter"):
        registry.validate({"research_sources": ["reddit", "twitter"]})
    clean = registry.validate(
        {"research_subreddits": " music, Music ,  ,synths", "research_terms": ""}
    )
    assert clean == {"research_subreddits": ("music", "synths"), "research_terms": ()}


# --- the API -------------------------------------------------------------------------
def test_api_queues_one_run_and_serves_the_archive():
    client = TestClient(app)
    first = client.post("/api/research/runs")
    assert first.status_code == 202 and first.json()["created"] is True
    second = client.post("/api/research/runs")
    assert second.status_code == 200 and second.json()["created"] is False

    runs = client.get("/api/research/runs").json()["runs"]
    assert [run["status"] for run in runs] == ["queued"]
    detail = client.get(f"/api/research/runs/{runs[0]['id']}").json()
    assert detail["topics"] == []
    assert client.get("/api/research/runs/999").status_code == 404

    sources = client.get("/api/research/sources").json()
    enabled = {row["key"] for row in sources["sources"] if row["enabled"]}
    assert enabled == {"hacker_news", "mastodon", "bluesky"}
    assert sources["terms"] == ["Audius"]


def test_api_refuses_a_run_with_every_source_off():
    registry.save({"research_sources": []})
    assert TestClient(app).post("/api/research/runs").status_code == 422


def test_use_topic_creates_a_one_shot_idea_that_remembers_its_topic():
    detail = _run(ask=_ask_citing("Audius opens its artist API"))
    topic_id = detail["topics"][0]["id"]
    client = TestClient(app)

    created = client.post(
        "/api/ideas",
        json={
            "topic": "On the Audius API",
            "content": "My take",
            "platforms": ["x"],
            "source_topic_id": topic_id,
        },
    )
    assert created.status_code == 201
    idea = get_idea(created.json()["idea_id"])
    assert idea["source_topic_id"] == topic_id and idea["kind"] == "one_shot"
    assert store.run_detail(detail["id"])["topics"][0]["used"] == 1

    missing = client.post(
        "/api/ideas",
        json={"topic": "x", "content": "y", "source_topic_id": 424242},
    )
    assert missing.status_code == 422


def test_a_reply_cut_off_mid_way_keeps_its_complete_topics():
    cut = '{"topics": [{"title": "A", "items": [1]}, {"title": "B", "items": [2]}, {"ti'
    assert [topic["title"] for topic in cluster.parse_reply(cut)] == ["A", "B"]
    with pytest.raises(cluster.ClusterError):
        cluster.parse_reply("I could not do that.")


def test_an_unusable_reply_is_asked_for_once_more():
    replies = iter(["", '{"topics": [{"title": "T", "items": [1]}]}'])

    async def ask(items):
        return next(replies)

    result = asyncio.run(cluster.cluster([{"id": 1, "title": "t"}], ask=ask))
    assert result.method == cluster.METHOD_MODEL and len(result.topics) == 1


def test_a_click_wakes_the_worker_instead_of_waiting_for_its_interval(monkeypatch):
    async def fake_run(run_id, **_):
        store.start_run(run_id)
        store.finish_run(
            run_id, status=store.DONE, method="code", source_stats={}, topics=[]
        )
        return {"run_id": run_id}

    monkeypatch.setattr(pipeline, "run", fake_run)
    monkeypatch.setattr(worker, "KINDS", {pipeline.JOB_KIND: worker.KINDS["research"]})

    async def scenario() -> str:
        stop = asyncio.Event()
        task = asyncio.create_task(worker.run_worker(stop, interval=60))
        await asyncio.sleep(0.1)  # the first, empty cycle has run
        assert worker.running()
        research_run, _ = await asyncio.to_thread(pipeline.queue_run)
        worker.wake()
        for _ in range(50):
            status = store.get_run(research_run["id"])["status"]
            if status == store.DONE:
                break
            await asyncio.sleep(0.05)
        stop.set()
        await task
        return status

    assert asyncio.run(scenario()) == store.DONE
    assert not worker.running()
