"""Resolve ``{{brand:key}}`` tokens into the operator's stored handle.

A draft body keeps the token through rewriting and rendering; only the final
per-platform step swaps it for that platform's username. An unknown brand, or
a brand with no handle on the target platform, becomes a visible
``⟨unresolved:key⟩`` marker plus a warning so the operator sees the gap
instead of shipping broken text. Publishing refuses such a body.
"""

from __future__ import annotations

import re

from autonomedia.core.database import brand_index

BRAND_TOKEN = re.compile(r"\{\{brand:([^{}]+)\}\}", re.IGNORECASE)
UNRESOLVED_MARKER = "⟨unresolved:"
UNRESOLVED_CLOSE = "⟩"

Warning = dict[str, str]


def resolve_brands(text: str, platform: str) -> tuple[str, list[Warning]]:
    """Replace every brand token for ``platform`` and collect one warning each.

    Duplicate tokens collapse to one warning, keyed by the token as typed.
    """
    if not text:
        return text, []
    index = brand_index()
    warnings: dict[str, Warning] = {}

    def replace(match: re.Match[str]) -> str:
        raw = match.group(0)
        key = match.group(1).strip()
        entry = index.get(key.casefold())
        if entry is None:
            warnings.setdefault(
                raw, {"token": raw, "key": key, "reason": "unknown"}
            )
            return f"{UNRESOLVED_MARKER}{key}{UNRESOLVED_CLOSE}"
        username = entry["handles"].get(platform)
        if not username:
            warnings.setdefault(
                raw,
                {"token": raw, "key": entry["key"], "reason": "no_handle"},
            )
            return f"{UNRESOLVED_MARKER}{entry['key']}{UNRESOLVED_CLOSE}"
        return str(username)

    return BRAND_TOKEN.sub(replace, text), list(warnings.values())


def unresolved_warnings(text: str) -> list[Warning]:
    """Describe every unresolved marker already stored in a draft body."""
    keys = dict.fromkeys(
        part.split(UNRESOLVED_CLOSE, 1)[0]
        for part in (text or "").split(UNRESOLVED_MARKER)[1:]
    )
    return [
        {
            "token": f"{UNRESOLVED_MARKER}{key}{UNRESOLVED_CLOSE}",
            "key": key,
            "reason": "unresolved",
        }
        for key in keys
    ]


__all__ = [
    "BRAND_TOKEN",
    "UNRESOLVED_CLOSE",
    "UNRESOLVED_MARKER",
    "resolve_brands",
    "unresolved_warnings",
]
