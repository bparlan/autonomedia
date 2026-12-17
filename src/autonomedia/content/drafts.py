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
from autonomedia.content.checks import Check, check_variant, failed
from autonomedia.content.mentions import Ledger, guard_mentions, ledger_mentions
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


class VariantRejected(VariantUnavailable):
    """A variant failed a mechanical check (P4.2), so nothing was stored."""

    def __init__(self, platform: str, checks: list[Check]) -> None:
        self.checks = checks
        names = ", ".join(f"{c.name} ({c.detail})" for c in failed(checks))
        super().__init__(f"the {platform} variant failed: {names}")


async def _generate_draft(
    idea: dict[str, Any],
    platform: str,
    *,
    avoid: list[str] | None = None,
    new_line: bool = False,
    earlier: list[str] | None = None,
    replaces: str | None = None,
) -> dict[str, Any]:
    """Resolve handles, rewrite, render and store one new draft spec.

    ``replaces`` names the variant this one continues (default: the pair's
    newest live row), so an older variant line can be redrafted too.

    With ``new_line`` (a reserve variant) the model must have written it (the
    verbatim template would repeat earlier text, which D3 forbids) and it must
    pass every mechanical check against ``earlier`` (P4.2) to be stored.
    """
    envelope = idea_envelope(idea)
    source_text = idea.get("base_content") or ""
    if not source_text.strip() and idea.get("link_url"):
        # A bare-URL idea has no body left after extraction; its one line is
        # the topic plus the link, which the model (or the template) can carry.
        topic = (idea.get("topic") or "").strip()
        source_text = f"{topic}\n\n{idea['link_url']}".strip()
    source, warnings, brand_hashtags = resolve_brands_with_tags(source_text, platform)
    # Only official accounts are tagged: the imported Mentions field goes
    # through the ledger, and the finished body is guarded below.
    ledger = Ledger()
    mentions, mention_tags = ledger_mentions(envelope["mentions"], platform, ledger)
    hashtags = [*envelope["hashtags"], *brand_hashtags, *mention_tags]
    if not source.strip():
        raise ValueError("draft body is empty")
    rewrite = await rewrite_for_platform(
        platform,
        source,
        topic=idea.get("topic") or "",
        hashtags=hashtags,
        mentions=mentions,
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
        mentions=mentions,
        link=envelope["link"],
        disclose=envelope["disclose"],
        profile_dir=str(settings.profile_dir(platform)),
    ).strip()
    body, _ = guard_mentions(body, platform, ledger)
    if not body:
        raise ValueError("draft body is empty")
    if len(body) > draft_limit(platform):
        raise ValueError(f"{platform} draft is {len(body)} characters after mentions")
    if new_line:
        checks = check_variant(
            body,
            platform=platform,
            link=envelope["link"],
            earlier=earlier if earlier is not None else avoid or [],
        )
        if failed(checks):
            raise VariantRejected(platform, checks)
    row = save_content(
        idea["id"],
        platform,
        body,
        provider=rewrite.provider,
        model=rewrite.model,
        replaces=replaces,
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
    idea: dict[str, Any], platform: str, *, replaces: str | None = None
) -> dict[str, Any]:
    """Generated from the current handles and append the result as a new spec.

    ``replaces`` redrafts that exact variant; by default the newest one.
    """
    return await _generate_draft(idea, platform, replaces=replaces)


async def generate_variant(
    idea: dict[str, Any],
    platform: str,
    avoid: list[str],
    earlier: list[str] | None = None,
) -> dict[str, Any]:
    """Write one reserve variant: a new line, worded unlike ``avoid`` (D3, D11).

    It is stored only if it passes the checks against ``earlier`` (every
    stored body of the pair; ``avoid`` when not given).
    """
    return await _generate_draft(
        idea, platform, avoid=avoid, new_line=True, earlier=earlier
    )


__all__ = [
    "VariantRejected",
    "VariantUnavailable",
    "ensure_draft",
    "generate_variant",
    "rerender_draft",
]
