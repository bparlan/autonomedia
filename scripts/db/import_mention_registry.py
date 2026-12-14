"""Import the legacy mention registry into the brands tables (idempotent).

Run once from the repository root:

    uv run python -m scripts.db.import_mention_registry

The registry file stays the seed source; this script never deletes or
overwrites an existing key or handle, so re-running it is safe.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from autonomedia.core.database import add_brand_handle, create_brand, init_db

REGISTRY_PATH = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "autonomedia"
    / "content"
    / "mention_registry.json"
)


def canonical_platform(name: str) -> str:
    """Fold the legacy ``twitter`` spelling onto the canonical ``x`` key."""
    lowered = name.strip().lower()
    return "x" if lowered == "twitter" else lowered


def _x_username(platforms: dict[str, Any]) -> str | None:
    """Pick the canonical ``x`` account; ``twitter`` is only the fallback."""
    fallback: str | None = None
    for name, username in platforms.items():
        if not username or canonical_platform(str(name)) != "x":
            continue
        if str(name).strip().lower() == "x":
            return str(username)
        if fallback is None:
            fallback = str(username)
    return fallback


def import_registry(registry: dict[str, Any]) -> tuple[int, int]:
    """Create missing brands and handles; return (brands added, handles added)."""
    brands_added = 0
    handles_added = 0
    for raw_key, entry in (registry.get("entities") or {}).items():
        key = str(raw_key).strip()
        if not key:
            continue
        display = str(entry.get("display_name") or key).strip() or key
        if create_brand(key, display) is not None:
            brands_added += 1
        platforms = entry.get("platforms") or {}
        handles: dict[str, str] = {}
        for name, username in platforms.items():
            platform = canonical_platform(str(name))
            if not username or platform == "x":
                continue
            handles.setdefault(platform, str(username))
        x_username = _x_username(platforms)
        if x_username is not None:
            handles["x"] = x_username
        for platform, username in handles.items():
            if add_brand_handle(key, platform, username):
                handles_added += 1
    return brands_added, handles_added


def main() -> int:
    init_db()
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    brands, handles = import_registry(registry)
    sys.stdout.write(f"imported={brands} handles={handles}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
