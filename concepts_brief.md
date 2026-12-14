# concepts_brief — Brand Ledger & per-platform handles

**Aim:** write once; each platform renders its own audited @handle, hashtags and length, so a wrong handle cannot ship and the ledger is the only brand registry.

**Confirmed:** handles-only (username + URL); `{{brand:key}}` tokens + picker, no auto-detect; unresolved = warning, publish blocked; manual re-check + 90 d stale badge; voice/length in platform profiles.

## Prior art (blocker)
`content/mention_registry.json` already holds display_name + per-platform handles (`x`/`twitter` duplicated); `content/transforms/entity_normalizer.py` resolves it by global `str.replace` — the rejected auto-detect, referenced only by its test. Import the data, delete `EntityNormalizer`.

## Minimal build
1. `brands(id, key UNIQUE COLLATE NOCASE, name, checked_at, archived_at)`; `brand_handles(brand_id, platform, username, profile_url, PK)`. `IF NOT EXISTS` only — SQLite cannot add NOT NULL/FK columns to `contents`.
2. `resolve_brands(text, platform) -> (text, warnings)` in `content/render.py`, before `rewrite_for_platform` and the limit check; never send URLs to the model. Unresolved → `⟨unresolved:key⟩`, publish 409 naming platform + token.
3. `/api/brands` GET/POST, PATCH `/{id}`, PUT `/{id}/handles/{platform}`, POST `/{id}/recheck|archive`, GET `/api/brands/tokens`. Call `async_init_db()` — only `init_db()` creates tables.
4. Rail: fifth item; rows = brands, columns = platforms, stale chip, archive not delete.
5. Drafts store rendered text, so handle edits never reach them: `rerender` appends a `spec_id` (revokes approval); keep `ledger_snapshot` JSON per row.

## Extras that pay
Re-render; `chars/limit` + unresolved count in compose; "no handle on platform X" report; neglect/rotation from `contents.body LIKE '%handle%'` (zero schema). Hashtag library only if `ideas.hashtags` fails; mention tracker needs polling (rejected); variants are `contents.spec_id`.

`ponytail:` two tables, one resolver, reuse the rail; add hashtag sets after the ledger proves it.
