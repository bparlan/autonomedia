# concepts_brief — Publishing the 2026-12 idea library

**Decisions:** same text returns on a per-idea interval (7 d); platforms by type (RefLink → x/bluesky/mastodon/threads, SelfPromotion → all six); every CSV variant is its own idea; chain stays compose-only (real submit Mastodon only); 003/019 `needs_review`; two empty rows skipped.

**Export:** 30 rows, no schedule, one link each — 16 referral links over 12 brands, 14 posts about own properties, 8 topics duplicated as variants. A link farm with a voice, not a calendar.

## Lenses
- contrarian — the spam unit is one link on several platforms the same day; dedupe on `link_url`.
- cost — each repeat is a Chromium launch; one daily cap beats a queue engine.
- ux — show `next_at`/`last_on`; pause is a status, not a column.
- migration — `scripts/ingest_content.py` `DROP TABLE`s ideas; legacy `approved` → `pending_rewrite`, `approved_at` NULL.
- sre — one JSON line per attempt; reconcile rows stuck in `publishing`.
- debt — `scheduled_at`, `cooldown_hours`, `ix_ideas_due` exist unread; publish substring-tests the JSON `platforms` string.
- catalyst — rotate variants via `contents.spec_id`; nothing new to store.

## Breaks today
1. `get_ready_ideas` ignores `scheduled_at` → every imported row composes on the next tick.
2. `check_publish_ready` refuses any `published` idea+platform → cycle 2 never runs.
3. Only mastodon/linkedin/x compose; bluesky/threads/facebook have profiles, no handler.

## Build order
1. `import` verb: upsert by id, no drop, targets per type, 003/019 `needs_review`.
2. Due filter + `scheduled_at = now + cooldown_hours`; parse `platforms` in `get_idea`.
3. Repeat-aware publish gate: cooldown + newest `content_id`.
4. Daily cap, same-`link_url` dedupe.
5. Rail: next/last, pause.

`ponytail:` no occurrence table, cron, calendar UI or variant table — `scheduled_at`, `cooldown_hours` and `spec_id` carry the loop.
