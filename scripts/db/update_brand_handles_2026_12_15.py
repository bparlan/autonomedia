"""Apply the verified 2026-12-15 brand-handle audit (idempotent).

Run from the repository root:

    uv run python -m scripts.db.update_brand_handles_2026_12_15

The source table was operator-reviewed against official profiles. Brands with
no official handle on a platform are left without that platform; the OpenAI
Mastodon row was an unofficial mirror and is removed.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from typing import Any

from autonomedia.core.brand_handles import split_handle
from autonomedia.core.config import settings

# brand key -> platform -> (username, explicit profile URL or None)
UPDATES: dict[str, dict[str, tuple[str, str | None]]] = {
    "audius": {
        "linkedin": (
            "audius-music",
            "https://www.linkedin.com/company/audius-music",
        ),
        "threads": ("@audius", None),
    },
    "binance": {
        "linkedin": ("binance", "https://www.linkedin.com/company/binance"),
        "threads": ("@binance", None),
        "facebook_pages": ("binance", "https://www.facebook.com/binance"),
    },
    "bparlan": {
        "mastodon": (
            "@siyah@mastodon.social",
            "https://mastodon.social/@siyah",
        ),
        "linkedin": ("bparlan", "https://www.linkedin.com/in/bparlan/"),
        "x": ("@bparlan", "https://x.com/bparlan"),
        "threads": ("@bparlan", "https://www.threads.net/@bparlan"),
        "bluesky": (
            "bparlan.bsky.social",
            "https://bsky.app/profile/bparlan.bsky.social",
        ),
        "facebook_pages": (
            "parlanart",
            "https://www.facebook.com/parlanart",
        ),
    },
    "cointerminal": {
        "linkedin": (
            "coin-terminal",
            "https://www.linkedin.com/company/coin-terminal",
        ),
    },
    "coolifyio": {
        "bluesky": ("@coolify.io", None),
    },
    "grass": {
        "facebook_pages": ("getgrassai", "https://www.facebook.com/getgrassai"),
    },
    "kalshi": {
        "linkedin": ("kalshi", "https://www.linkedin.com/company/kalshi"),
        "threads": ("@kalshi", None),
    },
    "Lombard Finance": {
        "linkedin": (
            "lombardfinance",
            "https://www.linkedin.com/company/lombardfinance",
        ),
    },
    "metamask": {
        "linkedin": ("metamask", "https://www.linkedin.com/company/metamask"),
        "threads": ("@metamask.io", None),
        "facebook_pages": (
            "metamask.io",
            "https://www.facebook.com/metamask.io",
        ),
    },
    "openai": {
        "linkedin": ("OpenAI", "https://www.linkedin.com/company/openai"),
        "threads": ("@openai", None),
        "facebook_pages": ("openai", "https://www.facebook.com/openai"),
    },
    "polymarket": {
        "linkedin": (
            "polymarket",
            "https://www.linkedin.com/company/polymarket",
        ),
        "bluesky": ("@polymarket.com", None),
    },
}

# Rows that were unofficial mirrors; the audit found no official account.
REMOVALS: tuple[tuple[str, str], ...] = (("openai", "mastodon"),)

# Every row in the operator table was checked, including the unchanged X-only
# brands, so the rail's freshness column reflects this audit.
CHECKED = (
    "audius",
    "bariadao",
    "binance",
    "bparlan",
    "cointerminal",
    "coolifyio",
    "farcaster_xyz",
    "grass",
    "kalshi",
    "Lombard Finance",
    "metamask",
    "openai",
    "polymarket",
    "taskonxyz",
    "trylimitless",
)


def _canonical_key(conn: sqlite3.Connection, key: str) -> str:
    row = conn.execute(
        "SELECT key FROM brands WHERE key = ? COLLATE NOCASE", (key,)
    ).fetchone()
    if row is None:
        raise SystemExit(f"unknown brand: {key}")
    return str(row[0])


def apply(conn: sqlite3.Connection) -> dict[str, Any]:
    written = 0
    removed = 0
    for key, platforms in UPDATES.items():
        brand_key = _canonical_key(conn, key)
        for platform, (raw, profile_url) in platforms.items():
            username, derived_url = split_handle(platform, raw)
            stored_url = (profile_url or "").strip() or derived_url
            conn.execute(
                """
                INSERT INTO brand_handles (brand_key, platform, username, profile_url)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(brand_key, platform) DO UPDATE SET
                    username = excluded.username,
                    profile_url = COALESCE(
                        excluded.profile_url, brand_handles.profile_url
                    )
                """,
                (brand_key, platform, username, stored_url),
            )
            written += 1
    for key, platform in REMOVALS:
        brand_key = _canonical_key(conn, key)
        cursor = conn.execute(
            "DELETE FROM brand_handles WHERE brand_key = ? AND platform = ?",
            (brand_key, platform),
        )
        removed += cursor.rowcount
    touched = 0
    for key in CHECKED:
        brand_key = _canonical_key(conn, key)
        cur = conn.execute(
            "UPDATE brands SET checked_at = CURRENT_TIMESTAMP WHERE key = ?",
            (brand_key,),
        )
        touched += cur.rowcount
    conn.commit()

    rows = []
    for key in CHECKED:
        brand_key = _canonical_key(conn, key)
        handles = {
            str(r[0]): {
                "username": str(r[1]),
                "profile_url": r[2],
            }
            for r in conn.execute(
                "SELECT platform, username, profile_url FROM brand_handles "
                "WHERE brand_key = ? ORDER BY platform",
                (brand_key,),
            )
        }
        rows.append({"key": brand_key, "handles": handles})
    return {
        "handles_written": written,
        "handles_removed": removed,
        "brands_checked": touched,
        "brands": rows,
    }


def main() -> int:
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        summary = apply(conn)
    finally:
        conn.close()
    sys.stdout.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
