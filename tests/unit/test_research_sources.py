"""Phase 7: each hot-topic source parses its own feed shape; no network here."""

from __future__ import annotations

import json

import pytest

from autonomedia.core.config import registry
from autonomedia.research.sources import SOURCES, Params, clean

GOOGLE_NEWS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>q</title>
<item><title>Audius adds artist tools - The Verge</title>
<link>https://news.google.com/rss/articles/abc?oc=5</link>
<pubDate>Wed, 16 Dec 2026 09:30:00 GMT</pubDate>
<description>&lt;a href="x"&gt;Audius adds artist tools&lt;/a&gt;</description>
<source url="https://www.theverge.com">The Verge</source></item>
</channel></rss>"""

TRENDS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0"><channel>
<item><title>solar eclipse</title><ht:approx_traffic>20,000+</ht:approx_traffic>
<pubDate>Wed, 16 Dec 2026 08:00:00 -0800</pubDate>
<ht:news_item><ht:news_item_title>Eclipse seen across Europe</ht:news_item_title>
<ht:news_item_url>https://example.com/eclipse</ht:news_item_url></ht:news_item>
</item></channel></rss>"""

HN = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<item><title>Show HN: A tiny database</title><link>https://example.org/db</link>
<description><![CDATA[<p>Article URL: https://example.org/db</p>
<p>Points: 412</p><p># Comments: 97</p>]]></description></item>
</channel></rss>"""

REDDIT = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>New open-source synth released</title>
<link href="https://www.reddit.com/r/music/comments/1/x/"/>
<updated>2026-12-16T10:00:00+00:00</updated>
<content type="html">&lt;table&gt;&lt;tr&gt;&lt;td&gt; submitted by /u/someone
&lt;a href="https://synth.example.com/release"&gt;[link]&lt;/a&gt;
&lt;a href="https://www.reddit.com/r/music/comments/1/x/"&gt;[comments]&lt;/a&gt;
&lt;/td&gt;&lt;/tr&gt;&lt;/table&gt;</content></entry>
</feed>"""

MASTODON_TAGS = json.dumps(
    [
        {
            "name": "Caturday",
            "url": "https://mastodon.social/tags/Caturday",
            "history": [{"day": "1", "uses": "1200", "accounts": "800"}],
        }
    ]
).encode()

MASTODON_LINKS = json.dumps(
    [
        {
            "url": "https://news.example.com/a",
            "title": "Open web wins a round",
            "description": "A court ruled…",
            "provider_name": "Example News",
            "history": [{"day": "1", "uses": "55", "accounts": "40"}],
        }
    ]
).encode()

BLUESKY = json.dumps(
    {
        "topics": [{"topic": "Winter Olympics", "link": "/profile/t/feed/olympics"}],
        "suggested": [],
    }
).encode()


def test_the_registry_and_the_settings_name_the_same_sources():
    assert set(SOURCES) == set(registry.RESEARCH_SOURCES)
    for key, source in SOURCES.items():
        assert source.label == registry.RESEARCH_SOURCES[key]


def test_google_news_batches_terms_into_last_day_searches():
    terms = tuple(f"term{i}" for i in range(10))
    urls = SOURCES["google_news"].urls(Params(terms=terms, region="TR", language="tr"))
    assert len(urls) == 2
    assert "when%3A1d" in urls[0] and "gl=TR" in urls[0] and "ceid=TR:tr" in urls[0]
    assert SOURCES["google_news"].urls(Params()) == []


def test_google_news_keeps_the_redirect_link_and_the_publisher():
    [item] = SOURCES["google_news"].parse(GOOGLE_NEWS, "u")
    assert item.url.startswith("https://news.google.com/rss/articles/")
    assert item.title == "Audius adds artist tools - The Verge"
    assert item.snippet == "The Verge"
    assert item.published_at == "2026-12-16T09:30:00+00:00"


def test_google_trends_reads_traffic_as_the_signal():
    [item] = SOURCES["google_trends"].parse(TRENDS, "https://x/rss?geo=US")
    assert item.title == "solar eclipse"
    assert item.signal == 20000
    assert item.url == "https://example.com/eclipse"
    assert item.snippet == "Eclipse seen across Europe"


def test_hacker_news_reads_points_and_comments():
    [item] = SOURCES["hacker_news"].parse(HN, "u")
    assert item.signal == 412
    assert item.snippet == "97 comments"


def test_reddit_prefers_the_linked_article_and_drops_boilerplate():
    assert SOURCES["reddit"].urls(Params()) == []
    assert SOURCES["reddit"].urls(Params(subreddits=("r/music",))) == [
        "https://www.reddit.com/r/music/top/.rss?t=day"
    ]
    [item] = SOURCES["reddit"].parse(REDDIT, "u")
    assert item.url == "https://synth.example.com/release"
    assert "submitted by" not in item.snippet


def test_mastodon_reads_tags_and_links_with_todays_uses():
    [tag] = SOURCES["mastodon"].parse(MASTODON_TAGS, "https://m/api/v1/trends/tags")
    assert (tag.title, tag.signal, tag.snippet) == (
        "#Caturday",
        1200,
        "800 accounts today",
    )
    [link] = SOURCES["mastodon"].parse(MASTODON_LINKS, "https://m/api/v1/trends/links")
    assert link.signal == 55 and link.snippet.startswith("Example News")


def test_bluesky_links_are_made_absolute():
    [item] = SOURCES["bluesky"].parse(BLUESKY, "u")
    assert item.url == "https://bsky.app/profile/t/feed/olympics"


def test_snippets_are_plain_text_and_capped():
    text = clean("<p>" + "word " * 200 + "</p>&amp;")
    assert "<" not in text and len(text) <= 280 and text.endswith("…")


def test_a_hostile_feed_is_refused_not_expanded():
    bomb = b"""<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">
    <!ENTITY b "&a;&a;&a;&a;">]><rss><channel><item><title>&b;</title>
    <link>https://x</link></item></channel></rss>"""
    with pytest.raises(Exception, match="(?i)entit"):
        SOURCES["hacker_news"].parse(bomb, "u")
