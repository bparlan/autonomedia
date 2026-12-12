"""Agentic draft rewriting through the FreeLLMAPI gateway.

One OpenAI-compatible chat completion runs when a draft is first rendered for
an idea/platform. The model supplies the body; ``content.render`` still applies
the platform's rules, so a stored draft is always a valid post. Nothing here
touches the browser, the database or the publish path.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from openai import AsyncOpenAI

from autonomedia.content.render import MODEL, PROVIDER, draft_limit
from autonomedia.core.config import settings

logger = logging.getLogger("autonomedia.llm")

GATEWAY_PROVIDER = "freellmapi"
TEMPLATE_PROVIDER = PROVIDER
TEMPLATE_MODEL = MODEL

_SYSTEM = (
    "You write one social post for one platform at a time. Return only the post "
    "body: no preamble, no explanation, no markdown, no surrounding quotes."
)

_LINKEDIN_RULE = (
    "First line: a title of at most 200 characters, no trailing period. "
    "Then a blank line, then the post body."
)


class RewriteError(RuntimeError):
    """The gateway answered, but not with a usable draft."""


@dataclass(frozen=True)
class Rewrite:
    """The body handed to the formatter, plus the provider that wrote it."""

    text: str
    provider: str
    model: str


def enabled() -> bool:
    """True when the model rewrite is switched on and the gateway is configured."""
    return (
        settings.llm_enabled
        and bool(settings.freellmapi_base_url)
        and bool(settings.freellmapi_api_key)
    )


def _prompt(platform: str, topic: str, content: str) -> str:
    limit = draft_limit(platform)
    rule = (
        _LINKEDIN_RULE
        if platform == "linkedin"
        else f"One post of at most {limit} characters."
    )
    return (
        f"Platform: {platform}\n"
        f"Hard limit: {limit} characters.\n"
        f"{rule}\n"
        "Keep the idea's claims and add no facts. No hashtags or mentions "
        "unless the idea has them.\n\n"
        f"Idea topic: {topic}\n"
        f"Idea notes: {content}\n\n"
        "Write the post."
    )


async def rewrite_for_platform(
    platform: str, content: str, *, topic: str = ""
) -> Rewrite:
    """Return the model's draft, or the idea verbatim when the model is off."""
    if not enabled() or not content.strip():
        return Rewrite(content, TEMPLATE_PROVIDER, TEMPLATE_MODEL)
    model = settings.freellmapi_model
    client = AsyncOpenAI(
        base_url=settings.freellmapi_base_url,
        api_key=settings.freellmapi_api_key,
        timeout=60.0,
        max_retries=1,
    )
    try:
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": _prompt(platform, topic, content)},
            ],
            max_tokens=max(400, draft_limit(platform) // 2),
            temperature=0.4,
            extra_body={"reasoning_effort": settings.freellmapi_reasoning_effort},
        )
    except Exception as exc:
        raise RewriteError(
            f"FreeLLMAPI rewrite failed for {platform}: {exc}"
        ) from exc
    finally:
        await client.close()
    text = (response.choices[0].message.content or "").strip()
    if not text:
        raise RewriteError(f"FreeLLMAPI returned an empty draft for {platform}")
    resolved = getattr(response, "model", None) or model
    logger.info(f"Rewrote idea for {platform} with {resolved}")
    return Rewrite(text, GATEWAY_PROVIDER, resolved)


__all__ = ["Rewrite", "RewriteError", "enabled", "rewrite_for_platform"]
