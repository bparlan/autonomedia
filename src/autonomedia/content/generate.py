"""Generate one draft per idea/platform that does not have one yet (M20).

Imported ideas carry a platform matrix but no text of their own beyond the
original post. This loop asks the same rewrite path the preview uses, applies
the platform formatter where one exists, and stores the result. Re-running it
is a no-op: an idea/platform with a stored draft is skipped, so editorial text
is never overwritten.

The model is opt-in through ``AUTONOMEDIA_LLM``; when it is off the original
text is stored verbatim (through the formatter when the platform has one).
"""

import json
from typing import Any

from autonomedia.ai.freellmapi import RewriteError
from autonomedia.content.drafts import ensure_draft
from autonomedia.core.database import (
    get_ideas_by_status,
    init_db,
    latest_content,
    update_idea_status,
)
from autonomedia.core.status import NEEDS_REVIEW

__all__ = ["generate_drafts"]


def _platforms(idea: dict[str, Any]) -> list[str]:
    raw = idea.get("platforms") or "[]"
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return []
    return [p for p in parsed if isinstance(p, str)]


async def generate_drafts(
    *, idea_ids: list[str] | None = None, dry_run: bool = False
) -> dict[str, int]:
    """Write missing drafts across the whole backlog, or a chosen subset.

    A failure on one platform marks the idea ``needs_review`` and moves on; the
    earlier successes stay stored. Nothing is approved and nothing is posted.
    """
    if not dry_run:
        init_db()

    ideas = get_ideas_by_status(None)
    if idea_ids is not None:
        wanted = set(idea_ids)
        ideas = [idea for idea in ideas if idea["id"] in wanted]

    report = {
        "ideas": 0,
        "created": 0,
        "skipped": 0,
        "needs_review": 0,
        "failed": 0,
    }

    for idea in ideas:
        platforms = _platforms(idea)
        if not platforms:
            continue
        report["ideas"] += 1

        for platform in platforms:
            if latest_content(idea["id"], platform) is not None:
                report["skipped"] += 1
                continue
            if dry_run:
                report["created"] += 1
                continue

            try:
                await ensure_draft(idea, platform)
            except RewriteError:
                update_idea_status(idea["id"], NEEDS_REVIEW)
                report["failed"] += 1
                continue
            except ValueError:
                # An empty or oversize body is rejected before compose; leave
                # the idea for editorial review instead of storing text the
                # platform would cut.
                update_idea_status(idea["id"], NEEDS_REVIEW)
                report["needs_review"] += 1
                continue
            report["created"] += 1

    return report
