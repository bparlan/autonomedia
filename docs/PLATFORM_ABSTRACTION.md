# Platform Abstraction Layer

## What this layer is

One contract for platform-specific browser interaction. A handler formats a
draft for its platform and types that text into the site's composer. It never
submits: the compose path publishes nothing.

Publishing, when an operator triggers it, lives in `autonomedia.publish` and is
reached only through the operator endpoint. No handler carries a publish path.

## Layering

| Layer | Owns |
|---|---|
| `browser/` | profile directory, fingerprint and viewport, session TTL, `connection_status` |
| `platforms/<name>/task_handler.py` | site URL, selectors, `format_post`, `compose` |
| `core/platform/` | handler registry and the `compose()` facade |
| `content/render.py` | deterministic formatting dispatch (`render_draft`, `draft_limit`) |
| `publish/` | the single operator-triggered submit, outside this layer |

Anti-detection, session and viewport configuration belong to `browser/`, not to
handlers. A handler receives a profile directory and reuses whatever session
that profile holds.

## Handler contract (`src/autonomedia/core/platform/base.py`)

Abstract methods — every handler implements all three:

- `format_post(content, tags, link) -> str` — render the canonical draft body
  with the platform's own rules. Pure and deterministic: no clock, RNG, network,
  or browser. `tags` and `link` are the caller-supplied envelope.
- `async compose(content, options) -> dict` — open the composer, type `content`
  verbatim, hold for evidence, and stop. Never clicks publish.
- `async get_rate_limit_status() -> dict` — the platform's configured limit.

Shared helpers provided by the base class: `ensure_profile`, `validate_auth`,
`type_like_human`, `read_composer_text`, `hold_seconds`,
`capture_compose_evidence`, `normalize_content`, `random_delay`, `log_event`,
plus the `CHARACTER_LIMITS` and `FIELD_LIMITS` tables.

`content` is always the stored draft. Formatting happened once, before storage
(`content/render.py`), so composing and previewing cannot disagree.

## Registry (`src/autonomedia/core/platform/__init__.py`)

| Function | Purpose |
|---|---|
| `get_handler(platform, browser_data_dir, task_id=None)` | handler instance by name |
| `get_supported_platforms()` | registered names, sorted |
| `register_handler(name, cls)` | add a platform without editing existing handlers |
| `get_handler(...).compose(...)` | the runtime path used by scheduler, preview, publish |
| `compose(content, options)` | facade: normalizes whitespace, then calls the handler |
| `normalize_content(content, options)` | markdown/whitespace normalization and field extraction |
| `get_platform_constraints(platform)` | declared limits and tone per platform |
| `adapt_content_for_platform(content, platform)` | constraint-aware adaptation |

The `compose()` facade normalizes whitespace before typing. The scheduler,
preview and publish paths call `handler.compose()` directly with the stored
draft, so the composer receives exactly the text the preview showed.

## Supported platforms

| Platform | Module | Draft limit used | Link appended by `format_post` |
|---|---|---|---|
| `mastodon` | `platforms/mastodon/task_handler.py` | `note` (500) | yes, last |
| `linkedin` | `platforms/linkedin/task_handler.py` | `summary` (3000) | no (LinkedIn unfurls pasted URLs) |
| `x` | `platforms/x/task_handler.py` | `tweet` (280) | yes, last, then truncation |
| `threads` | `platforms/threads/task_handler.py` | `post` (500) | yes, last |
| `bluesky` | `platforms/bluesky/task_handler.py` | `post` (300) | yes, last |
| `facebook_pages` | `platforms/facebook_pages/task_handler.py` | `post` (63206) | yes, after a blank line |

All six packages hold a registered handler and a per-platform permalink
verifier. `get_supported_platforms()` returns all six. Draft generation and
composition can target any of them; publishing remains limited by
`PUBLISH_PLATFORMS` (default `mastodon`) until that platform's supervised real
post proves its composer, click target and permalink.

`core.config.platforms` declares the same six connectable platforms, each with
its sign-in URL, handle field and the cookie that proves a login. A platform is
"green" only after `session.json` records that proof.

## Usage

```python
from autonomedia.core.platform import get_handler, get_supported_platforms

handler = get_handler("mastodon", "runtime/browser_profiles/mastodon")
text = handler.format_post(idea_body, ["Alpha"], "https://example.com/post")
result = await handler.compose(text, {"hold_seconds": 5})
```

## Extending to a new platform

1. Create `src/autonomedia/platforms/<name>/task_handler.py` with a subclass of
   `PlatformHandler`.
2. Implement `format_post`, `compose` and `get_rate_limit_status`; set
   `CHARACTER_LIMITS`, `FIELD_LIMITS`, and the selector lists `compose` uses.
3. Add the class to `_HANDLERS` in `core/platform/__init__.py`, to
   `_HANDLERS` plus `_LIMIT_KEYS` in `content/render.py`, and to the
   `PUBLISH_PLATFORMS`-eligible set by proving its composer, click target and
   permalink verifier.
4. Add a profile row for the platform so `connections` can report it.

## Non-goals

- Automatic retries or parallel publishing: one click per attempt, then evidence.
- API or OAuth authentication: the runtime drives real browser sessions.
- Batch posting multiple contents in one call.
- Analytics on published performance; the runtime records attempts, not reach.

## What the runtime actually does for anti-detection

- One fixed fingerprint per host (Chromium UA for the host OS, viewport
  1440x900) taken from the session file; viewports are not randomized.
- Human-speed typing, jittered delays between actions, and session health
  checks before composing.
- No retry loop inside handlers: a failed compose is recorded in
  `post_history` and surfaced to the operator, not retried silently.

## Evidence

Every compose attempt writes a screenshot to `storage/screenshots/` and a
`post_history` row carrying the draft `content_id`, status, read-back match and
evidence path. That pair is the proof the text reached the composer.

## Non-goals

- Submitting content, retry queues, scheduling dispatch.
- API or OAuth authentication: the runtime drives real browser sessions.
- Batch posting multiple drafts in one call.
- Analytics on published performance, because nothing is published.
