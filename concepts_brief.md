# concepts_brief - Platforms: Threads, Bluesky, Facebook Pages

All seven lenses rejected appending to `PLATFORMS`: it is a capability registry (seeds `connections`, admits `PUT /contents`, raises from `get_handler`), not a display list. Declare, don't enable: read-only `planned` rows until a real connector exists.

## Lenses
- **contrarian** - `PLATFORMS += 3` invents support; ship a reserved list surfaced as `planned`, excluded from the green count.
- **cost** - ~0.5 ms per row per 30 s poll; real cost is per connected profile (51 MB) and per false green: `connect.py:76` accepts any cookie, so `did`/`datr` go green.
- **ux** - slugs leak (`facebook_pages: uninitialized`), un-fixable rows get error red, Connect 422s, badge divides by 6 so "all connected" is unreachable. Split Connected (operable) from Planned (muted, no buttons); count operable only.
- **migration** - additive, rollback-safe; flip `PLATFORMS` last, atomically with URLs/cookies/handlers. `preview.py:48` hardcodes three; `PUBLISHABLE_PLATFORMS` stays `{mastodon}`.
- **sre** - one new terminal state `unsupported`; one predicate gates above `connection_status()`; `connect` answers 501; warn once at startup.
- **debt** - ten hand-written lists; `if (!card) continue` makes HTML authoritative. Consume `/api/connections`; delete the hardcoded blocks; fold `PLATFORMS` + URL defaults + `SESSION_COOKIES` into one record.
- **catalyst** - `PlatformSpec(name, label, login_url, session_cookies|None, composer, stage)`: going live means flipping `stage` and filling cookie names.

## Build order
1. `PLATFORM_META` single source; `PLATFORMS` = operable names; any-cookie fallback refuses.
2. `/api/connections` appends planned rows (`status: planned`, `connectable: false`); badge counts operable.
3. Cards render from the API; planned cards show label + note, no input/buttons; rail muted.
4. Move the three-tuple pins and the `PLATFORM_ABSTRACTION.md` table.

`ponytail:` no schema change, no handler stubs, no new colors - existing status vocabulary plus one string.
