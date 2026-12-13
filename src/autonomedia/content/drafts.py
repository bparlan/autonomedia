"""The one rule that decides which text a platform will receive.

The scheduler types the draft this module returns and the preview endpoint shows
it, so both sides cannot drift: an existing draft row wins, and only a first use
rewrites the idea through the model, formats it and stores it.
"""

from typing import Any

from autonomedia.ai.freellmapi import rewrite_for_platform
from autonomedia.content.render import idea_envelope, render_draft
from autonomedia.core.config import settings
from autonomedia.core.database import latest_content, save_content


async def ensure_draft(idea: dict[str, Any], platform: str) -> dict[str, Any]:
    """Return the newest stored draft, rewriting and storing one on first use."""
    idea_id = idea["id"]
    draft = latest_content(idea_id, platform)
    if draft is not None:
        return draft
    envelope = idea_envelope(idea)
    rewrite = await rewrite_for_platform(
        platform,
        idea.get("base_content") or "",
        topic=idea.get("topic") or "",
        hashtags=envelope["hashtags"],
        mentions=envelope["mentions"],
        link=envelope["link"],
        disclose=envelope["disclose"],
    )
    body = render_draft(
        platform,
        rewrite.text,
        hashtags=envelope["hashtags"],
        mentions=envelope["mentions"],
        link=envelope["link"],
        disclose=envelope["disclose"],
        profile_dir=str(settings.profile_dir(platform)),
    )
    return save_content(
        idea_id, platform, body, provider=rewrite.provider, model=rewrite.model
    )


__all__ = ["ensure_draft"]
