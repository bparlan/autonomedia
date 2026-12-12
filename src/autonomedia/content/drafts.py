"""The one rule that decides which text a platform will receive.

The scheduler types the draft this module returns and the preview endpoint shows
it, so both sides cannot drift: an existing draft row wins, and only a first use
renders and stores a new one.
"""

from typing import Any

from autonomedia.content.render import MODEL, PROVIDER, render_draft
from autonomedia.core.config import settings
from autonomedia.core.database import latest_content, save_content


def ensure_draft(idea: dict[str, Any], platform: str) -> dict[str, Any]:
    """Return the newest stored draft, rendering and storing one on first use."""
    idea_id = idea["id"]
    draft = latest_content(idea_id, platform)
    if draft is not None:
        return draft
    body = render_draft(
        platform,
        idea.get("base_content") or "",
        profile_dir=str(settings.profile_dir(platform)),
    )
    return save_content(idea_id, platform, body, provider=PROVIDER, model=MODEL)


__all__ = ["ensure_draft"]
