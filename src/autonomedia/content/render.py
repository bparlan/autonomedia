"""Deterministic per-platform draft rendering.

The template provider owns no posting logic: it reuses each platform's handler
formatter, and the runtime types the rendered text into the composer verbatim.
This module is the only place formatting happens; the LLM provider in
``ai/freellmapi`` supplies the body and these rules still apply on top.
"""

from collections.abc import Sequence

from autonomedia.core.platform.base import PlatformHandler
from autonomedia.platforms.linkedin.task_handler import LinkedInHandler
from autonomedia.platforms.mastodon.task_handler import MastodonHandler
from autonomedia.platforms.x.task_handler import XHandler

PROVIDER = "template"
MODEL = "v1"

_HANDLERS: dict[str, type[PlatformHandler]] = {
    "linkedin": LinkedInHandler,
    "mastodon": MastodonHandler,
    "x": XHandler,
}

_LIMIT_KEYS = {
    "linkedin": "summary",
    "mastodon": "note",
    "x": "tweet",
}


def render_draft(
    platform: str,
    content: str,
    *,
    hashtags: Sequence[str] | None = None,
    link: str | None = None,
    profile_dir: str = "",
) -> str:
    """Render ``content`` for one platform with that platform's own rules."""
    handler = _HANDLERS.get(platform)
    if handler is None:
        raise ValueError(f"unsupported platform: {platform}")
    return handler(profile_dir).format_post(content, list(hashtags or []), link)


def draft_limit(platform: str) -> int:
    """Longest body one post may carry, read from the platform's own handler."""
    handler = _HANDLERS.get(platform)
    if handler is None:
        raise ValueError(f"unsupported platform: {platform}")
    return handler.CHARACTER_LIMITS[_LIMIT_KEYS[platform]]


__all__ = ["MODEL", "PROVIDER", "draft_limit", "render_draft"]
