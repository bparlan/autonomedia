"""The one rule that decides which text a platform will receive.

The scheduler types the draft this module returns and the preview endpoint shows
it, so both sides cannot drift: an existing draft row wins, and only a first use
rewrites the idea through the model, formats it and stores it.

Brand tokens resolve *before* rewriting and storage, so a stored body already
contains the platform's username or hashtag; fallback hashtags also join the
renderer envelope so a rewrite cannot drop them. An unknown token survives as a
visible marker and an accompanying warning.
"""

from typing import Any

from autonomedia.ai.freellmapi import GATEWAY_PROVIDER, rewrite_for_platform
from autonomedia.content.brands import resolve_brands_with_tags
from autonomedia.content.render import draft_limit, idea_envelope, render_draft
from autonomedia.core.config import settings
from autonomedia.core.database import latest_content, save_content


def _decorate(
    row: dict[str, Any],
    platform: str,
    warnings: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    body = row.get("body") or ""
    return {
        **row,
        "warnings": warnings or [],
        "chars": len(body),
        "limit": draft_limit(platform),
    }


class VariantUnavailable(RuntimeError):
    """The model did not write a fresh variant, so nothing was stored."""


async def _generate_draft(
    idea: dict[str, Any],
    platform: str,
    *,
    avoid: list[str] | None = None,
    new_line: bool = False,
) -> dict[str, Any]:
    """Resolve handles, rewrite, render and store one new draft spec.

    With ``new_line`` (a reserve variant) the model must have written it:
    the verbatim template would repeat earlier text, which D3 forbids.
    """
    envelope = idea_envelope(idea)
    source_text = idea.get("base_content") or ""
    if not source_text.strip() and idea.get("link_url"):
        # A bare-URL idea has no body left after extraction; its one line is
        # the topic plus the link, which the model (or the template) can carry.
        topic = (idea.get("topic") or "").strip()
        source_text = f"{topic}\n\n{idea['link_url']}".strip()
    source, warnings, brand_hashtags = resolve_brands_with_tags(
        source_text, platform
    )
    hashtags = [*envelope["hashtags"], *brand_hashtags]
    if not source.strip():
        raise ValueError("draft body is empty")
    rewrite = await rewrite_for_platform(
        platform,
        source,
        topic=idea.get("topic") or "",
        hashtags=hashtags,
        mentions=envelope["mentions"],
        link=envelope["link"],
        disclose=envelope["disclose"],
        avoid=avoid,
    )
    if new_line and rewrite.provider != GATEWAY_PROVIDER:
        raise VariantUnavailable(
            f"the model did not write a {platform} variant (got {rewrite.provider})"
        )
    body = render_draft(
        platform,
        rewrite.text,
        hashtags=hashtags,
        mentions=envelope["mentions"],
        link=envelope["link"],
        disclose=envelope["disclose"],
        profile_dir=str(settings.profile_dir(platform)),
    ).strip()
    if not body:
        raise ValueError("draft body is empty")
    if new_line and body.strip() in {text.strip() for text in avoid or []}:
        raise VariantUnavailable(f"the {platform} variant repeated an earlier post")
    row = save_content(
        idea["id"],
        platform,
        body,
        provider=rewrite.provider,
        model=rewrite.model,
        new_line=new_line,
    )
    return _decorate(row, platform, warnings)


async def ensure_draft(idea: dict[str, Any], platform: str) -> dict[str, Any]:
    """Return the newest stored draft, rewriting and storing one on first use."""
    draft = latest_content(idea["id"], platform)
    if draft is not None:
        return _decorate(draft, platform)
    return await _generate_draft(idea, platform)


async def rerender_draft(
    idea: dict[str, Any], platform: str
) -> dict[str, Any]:
    """Generated from the current handles and append the result as a new spec."""
    return await _generate_draft(idea, platform)


async def generate_variant(
    idea: dict[str, Any], platform: str, avoid: list[str]
) -> dict[str, Any]:
    """Write one reserve variant: a new line, worded unlike ``avoid`` (D3, D11)."""
    return await _generate_draft(idea, platform, avoid=avoid, new_line=True)


__all__ = ["VariantUnavailable", "ensure_draft", "generate_variant", "rerender_draft"]
