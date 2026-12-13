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

from autonomedia.ai.freellmapi import RewriteError, rewrite_for_platform
from autonomedia.content.render import idea_envelope, render_draft
from autonomedia.core.database import (
    get_ideas_by_status,
    init_db,
    latest_content,
    save_content,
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


def _seed(idea: dict[str, Any]) -> tuple[str, str]:
    """Return ``(topic, content)`` for the rewrite prompt.

    A bare-URL row has no body left after extraction; its one line is the
    exported topic plus the link, which the model (or the template) can carry.
    """
    topic = (idea.get("topic") or "").strip()
    content = (idea.get("base_content") or "").strip()
    link = idea.get("link_url")
    if not content and link:
        content = f"{topic}\n\n{link}".strip()
    return topic, content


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
        topic, content = _seed(idea)
        envelope = idea_envelope(idea)

        for platform in platforms:
            if latest_content(idea["id"], platform) is not None:
                report["skipped"] += 1
                continue
            if dry_run:
                report["created"] += 1
                continue

            if not content:
                update_idea_status(idea["id"], NEEDS_REVIEW)
                report["needs_review"] += 1
                continue

            try:
                rewrite = await rewrite_for_platform(
                    platform,
                    content,
                    topic=topic,
                    hashtags=envelope["hashtags"],
                    mentions=envelope["mentions"],
                    link=envelope["link"],
                    disclose=envelope["disclose"],
                )
            except RewriteError:
                update_idea_status(idea["id"], NEEDS_REVIEW)
                report["failed"] += 1
                continue

            body = rewrite.text.strip()
            if not body:
                update_idea_status(idea["id"], NEEDS_REVIEW)
                report["needs_review"] += 1
                continue

            try:
                body = render_draft(
                    platform,
                    body,
                    hashtags=envelope["hashtags"],
                    mentions=envelope["mentions"],
                    link=envelope["link"],
                    disclose=envelope["disclose"],
                )
            except ValueError:
                # An oversize body is rejected before compose; leave the idea
                # for editorial review instead of storing text the platform
                # would cut.
                update_idea_status(idea["id"], NEEDS_REVIEW)
                report["needs_review"] += 1
                continue

            save_content(
                idea["id"],
                platform,
                body,
                provider=rewrite.provider,
                model=rewrite.model,
            )
            report["created"] += 1

    return report
