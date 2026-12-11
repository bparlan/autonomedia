"""Deterministic platform-specific rewriting.

The Gemini path was removed: the only provider import did not exist, so every
post with ``GEMINI_API_KEY`` set logged a missing-module warning. Posting now
always uses the deterministic template below.
"""


def deterministic_rewrite(
    base_content: str, platform: str, reference_link: str | None = None
) -> str:
    """Simple deterministic rewriter for a platform."""
    if platform == "mastodon":
        title = base_content[:200].strip()
        if title.endswith("."):
            title = title[:-1]
        body = base_content[200:].strip()
        out = title
        if body:
            out = out + " " + body
        if reference_link:
            out = out + " " + reference_link
        if len(out) > 500:
            out = out[:497] + "..."
        return out
    elif platform == "linkedin":
        title = base_content[:200].strip()
        if title.endswith("."):
            title = title[:-1]
        summary = base_content[200:].strip()
        if len(summary) > 2500:
            summary = summary[:2497] + "..."
        out = title
        if summary:
            out = out + " " + summary
        if reference_link:
            out = out + " " + reference_link
        return out
    elif platform == "x":
        out = base_content.strip()
        if reference_link:
            spacer = " " if out else ""
            if len(out) + len(spacer) + len(reference_link) > 280:
                out = out[: 280 - len(reference_link) - 4] + "... " + reference_link
            else:
                out = out + spacer + reference_link
        if len(out) > 280:
            out = out[:277] + "..."
        return out
    else:
        return base_content


def rewrite_for_platform(
    base_content: str, platform: str, reference_link: str | None = None
) -> str:
    """Return a deterministic platform-specific variant of the content."""
    return deterministic_rewrite(base_content, platform, reference_link)
