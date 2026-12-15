"""Canonical brand-handle parsing shared by writes and token resolution.

Operators paste profile URLs into the handle editor. The database stores a
mention-ready handle, not a URL, and keeps the original URL as the profile
link. Reads normalize legacy URL rows too, so a draft never carries a URL in
mention position.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

_URL = re.compile(r"^https?://", re.IGNORECASE)


def _parts(path: str) -> list[str]:
    return [part for part in path.split("/") if part]


def _at(value: str) -> str:
    return value if value.startswith("@") else f"@{value}"


def _url_handle(platform: str, value: str) -> str:
    parsed = urlparse(value)
    parts = _parts(parsed.path)
    host = (parsed.hostname or "").lower()

    if platform == "mastodon":
        for part in parts:
            if part.startswith("@"):
                local = part[1:].split("@", 1)[0]
                return f"@{local}@{host}" if host else f"@{local}"
        return _at(parts[-1]) if parts else value

    if platform == "linkedin":
        for marker in ("in", "company", "school", "showcase"):
            if marker in parts:
                index = parts.index(marker)
                if index + 1 < len(parts):
                    return parts[index + 1]
        return parts[-1] if parts else value

    if platform == "facebook_pages":
        if len(parts) > 1 and parts[0].lower() == "pages":
            return parts[1]
        return parts[-1] if parts else value

    if platform in {"x", "twitter", "threads"}:
        slug = parts[-1] if parts else ""
        return _at(slug) if slug else value

    if platform == "bluesky":
        if len(parts) > 1 and parts[0].lower() == "profile":
            return parts[1]
        return host or (parts[-1] if parts else value)

    return parts[-1] if parts else value


def canonical_handle(platform: str, raw: str) -> str:
    """Return the mention-ready form of a stored handle or profile URL."""
    text = (raw or "").strip()
    if not text:
        return ""
    return _url_handle(platform, text) if _URL.match(text) else text


def split_handle(platform: str, raw: str) -> tuple[str, str | None]:
    """Return ``(mention-ready handle, original profile URL when supplied)``."""
    text = (raw or "").strip()
    if not text:
        return "", None
    if not _URL.match(text):
        return text, None
    return _url_handle(platform, text), text


__all__ = ["canonical_handle", "split_handle"]
