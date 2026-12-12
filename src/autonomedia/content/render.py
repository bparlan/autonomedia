"""Deterministic per-platform draft rendering.

The template provider owns no posting logic: it reuses each platform's handler
formatter, and the runtime types the rendered text into the composer verbatim.
This module is the only place formatting happens. A future LLM provider plugs in
beside it without touching these rules.
"""

from collections.abc import Sequence

from autonomedia.platforms.linkedin.task_handler import LinkedInHandler
from autonomedia.platforms.mastodon.task_handler import MastodonHandler
from autonomedia.platforms.x.task_handler import XHandler

PROVIDER = "template"
MODEL = "v1"


def _split_title(content: str) -> tuple[str, str]:
    """Return the first non-empty line as a title and the rest as a summary."""
    lines = [line for line in content.strip().splitlines() if line.strip()]
    if not lines:
        return "", ""
    return lines[0].strip(), "\n".join(lines[1:]).strip()


def render_draft(
    platform: str,
    content: str,
    *,
    hashtags: Sequence[str] | None = None,
    link: str | None = None,
    profile_dir: str = "",
) -> str:
    """Render ``content`` for one platform with that platform's own rules."""
    tags = list(hashtags or [])
    if platform == "mastodon":
        return MastodonHandler(profile_dir).format_post(content, tags, link)
    if platform == "x":
        return XHandler(profile_dir).format_tweet(content, tags, link)
    if platform == "linkedin":
        title, summary = _split_title(content)
        return LinkedInHandler(profile_dir).format_post(title, summary, tags, link)
    raise ValueError(f"unsupported platform: {platform}")


__all__ = ["MODEL", "PROVIDER", "render_draft"]
