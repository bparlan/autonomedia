"""How ideas use the brand ledger: tokens, typed handles, and missing handles.

An idea should name a brand with ``{{brand:key}}`` so each platform gets that
brand's own handle (or its hashtag). A handle typed by hand (``@BariaDAO``)
goes out verbatim everywhere. This module finds typed handles, matches them
to brands, converts them to tokens, and reports which handles the ideas need
most, so the Brand page can say what to fill in first.

A typed mention matches a brand when, ignoring case, it equals the brand key,
its display name without spaces, or one of its stored handles (with or without
``@``, or the local part of a ``@user@instance`` handle). A mention no brand
matches is *untracked*: a candidate for a new brand. Hashtags are left alone.

Everything here is read-only except :func:`convert_idea`, which goes through
``database.edit_idea`` (it records ``idea.edited`` and keeps the drafts).
"""

from __future__ import annotations

import json
import re
from typing import Any

from autonomedia.content.brands import BRAND_TOKEN
from autonomedia.core.config import CONNECTABLE_PLATFORMS
from autonomedia.core.database import _db_lock, edit_idea, get_pool, list_brands

# ``@name``, ``@name.bsky.social`` or ``@user@instance.tld``; not an e-mail
# (a word character before) and not a URL path (a slash before). A trailing
# full stop ends the sentence, not the handle.
MENTION = re.compile(
    r"(?<![\w@/])@([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*)(@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)?"
)


def _aliases(brands: list[dict[str, Any]]) -> dict[str, str]:
    """``{casefolded alias: brand key}``; the first brand to claim an alias wins."""
    found: dict[str, str] = {}
    for brand in sorted(brands, key=lambda row: row["key"].casefold()):
        names = [brand["key"], str(brand.get("display_name") or "").replace(" ", "")]
        for handle in (brand.get("handles") or {}).values():
            username = str(
                handle.get("username") if isinstance(handle, dict) else handle
            )
            bare = username.strip().lstrip("@")
            names += [bare, bare.split("@", 1)[0]]
        for name in names:
            if name:
                found.setdefault(name.casefold(), brand["key"])
    return found


def mentions(text: str, aliases: dict[str, str]) -> list[dict[str, Any]]:
    """Every typed mention in ``text`` with the brand it names (or ``None``)."""
    found = []
    for match in MENTION.finditer(text or ""):
        local, instance = match.group(1), match.group(2) or ""
        key = aliases.get(f"{local}{instance}".casefold()) or aliases.get(
            local.casefold()
        )
        found.append(
            {
                "mention": match.group(0),
                "brand_key": key,
                "start": match.start(),
                "end": match.end(),
            }
        )
    return found


def convert_text(
    text: str, aliases: dict[str, str]
) -> tuple[str, list[dict[str, Any]]]:
    """Replace every typed mention a brand matches with its token."""
    converted = [hit for hit in mentions(text, aliases) if hit["brand_key"]]
    result = text
    for hit in reversed(converted):  # right to left keeps earlier offsets valid
        token = "{{brand:" + hit["brand_key"] + "}}"
        result = result[: hit["start"]] + token + result[hit["end"] :]
    return result, [
        {"mention": hit["mention"], "brand_key": hit["brand_key"]} for hit in converted
    ]


def current_aliases() -> dict[str, str]:
    return _aliases(list_brands())


def _ideas() -> list[dict[str, Any]]:
    with _db_lock:
        rows = (
            get_pool()
            .execute(
                "SELECT id, topic, base_content, platforms FROM ideas "
                "WHERE archived_at IS NULL ORDER BY topic COLLATE NOCASE"
            )
            .fetchall()
        )
    ideas = []
    for row in rows:
        try:
            targets = [str(p) for p in json.loads(row["platforms"] or "[]")]
        except ValueError:
            targets = []
        ideas.append({**dict(row), "targets": targets})
    return ideas


def typed_brands(text: str, aliases: dict[str, str]) -> list[dict[str, str]]:
    """The typed mentions in ``text`` that a brand matches, once each."""
    seen: dict[str, dict[str, str]] = {}
    for hit in mentions(text, aliases):
        if hit["brand_key"]:
            seen.setdefault(
                hit["mention"].casefold(),
                {"mention": hit["mention"], "brand_key": hit["brand_key"]},
            )
    return list(seen.values())


def usage() -> dict[str, Any]:
    """Per brand: ideas using its token, ideas typing it, handles they need.

    ``fill_first`` ranks missing handles by how many active ideas would use
    them (a token or typed mention of the brand, targeting that platform).
    ``untracked`` lists typed mentions no brand matches.
    """
    brands = list_brands()
    aliases = _aliases(brands)
    by_key = {brand["key"].casefold(): brand for brand in brands}
    token_ideas: dict[str, list[str]] = {key: [] for key in by_key}
    typed_ideas: dict[str, list[dict[str, Any]]] = {key: [] for key in by_key}
    needs: dict[tuple[str, str], set[str]] = {}
    untracked: dict[str, dict[str, Any]] = {}

    for idea in _ideas():
        text = idea["base_content"] or ""
        uses: set[str] = set()
        for raw in BRAND_TOKEN.findall(text):
            key = raw.strip().casefold()
            if key in by_key and idea["id"] not in token_ideas[key]:
                token_ideas[key].append(idea["id"])
                uses.add(key)
        typed: dict[str, list[str]] = {}
        for hit in mentions(text, aliases):
            if hit["brand_key"] is None:
                entry = untracked.setdefault(
                    hit["mention"].casefold(), {"mention": hit["mention"], "ideas": []}
                )
                if idea["id"] not in [row["idea_id"] for row in entry["ideas"]]:
                    entry["ideas"].append(
                        {"idea_id": idea["id"], "topic": idea["topic"]}
                    )
                continue
            key = hit["brand_key"].casefold()
            typed.setdefault(key, [])
            if hit["mention"] not in typed[key]:
                typed[key].append(hit["mention"])
            uses.add(key)
        for key, written in typed.items():
            typed_ideas[key].append(
                {"idea_id": idea["id"], "topic": idea["topic"], "mentions": written}
            )
        for key in uses:
            handles = by_key[key].get("handles") or {}
            for platform in idea["targets"]:
                if platform in CONNECTABLE_PLATFORMS and platform not in handles:
                    needs.setdefault((key, platform), set()).add(idea["id"])

    rows = []
    for key, brand in by_key.items():
        counts = sorted(
            (-len(ids), platform)
            for (brand_key, platform), ids in needs.items()
            if brand_key == key
        )
        missing = [
            {"platform": platform, "ideas": -negative} for negative, platform in counts
        ]
        rows.append(
            {
                "key": brand["key"],
                "display_name": brand["display_name"],
                "token_ideas": token_ideas[key],
                "typed_ideas": typed_ideas[key],
                "needed_handles": missing,
            }
        )
    fill_first = sorted(
        (
            {
                "key": by_key[key]["key"],
                "display_name": by_key[key]["display_name"],
                "platform": platform,
                "ideas": len(ids),
            }
            for (key, platform), ids in needs.items()
        ),
        key=lambda row: (-row["ideas"], row["key"].casefold(), row["platform"]),
    )
    return {
        "brands": rows,
        "fill_first": fill_first,
        "untracked": sorted(untracked.values(), key=lambda row: -len(row["ideas"])),
        "typed_ideas": len(
            {row["idea_id"] for rows in typed_ideas.values() for row in rows}
        ),
    }


def convert_idea(
    idea_id: str,
) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]] | None:
    """Turn an idea's typed brand handles into tokens.

    Returns ``(idea, changed fields, converted mentions)``, or ``None`` when
    the idea is unknown. Nothing to convert changes nothing.
    """
    with _db_lock:
        row = (
            get_pool()
            .execute("SELECT base_content FROM ideas WHERE id = ?", (idea_id,))
            .fetchone()
        )
    if row is None:
        return None
    text, converted = convert_text(row["base_content"] or "", current_aliases())
    result = edit_idea(idea_id, base_content=text if converted else None)
    if result is None:
        return None
    idea, changed = result
    return idea, changed, converted


__all__ = [
    "MENTION",
    "convert_idea",
    "convert_text",
    "current_aliases",
    "mentions",
    "typed_brands",
    "usage",
]
