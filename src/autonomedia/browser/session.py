"""Local browser session plane: one ``session.json`` per platform profile.

The session file is the only thing the runtime reads to decide whether a
platform is connected. It holds no secrets (no cookies, no tokens, no
passwords): the login state itself lives in the Playwright profile directory,
while ``session.json`` records who was verified, when, and the deterministic
fingerprint reused on every launch.
"""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from autonomedia.core.status import EXPIRED, GREEN, UNINITIALIZED

SESSION_FILENAME = "session.json"
SESSION_TTL = timedelta(hours=24)
FIELDS = ("handle", "verified_at", "viewport", "user_agent")

# One fixed descriptor per host OS: the same machine always looks the same.
_UA_TEMPLATES = {
    "darwin": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "linux": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "win32": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
}
_DEFAULT_UA = _UA_TEMPLATES["linux"]
VIEWPORT = {"width": 1440, "height": 900}



def fingerprint() -> dict[str, Any]:
    """Return the deterministic user agent and viewport for this host."""
    platform = "win32" if sys.platform.startswith("win") else sys.platform
    return {
        "user_agent": _UA_TEMPLATES.get(platform, _DEFAULT_UA),
        "viewport": dict(VIEWPORT),
    }


def session_path(profile_dir: str | Path) -> Path:
    return Path(profile_dir) / SESSION_FILENAME


def read_session(profile_dir: str | Path) -> dict[str, Any] | None:
    """Return the allowlisted session payload, or ``None`` when absent/damaged."""
    path = session_path(profile_dir)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    session = {key: raw[key] for key in FIELDS if key in raw}
    return session or None


def write_session(
    profile_dir: str | Path,
    handle: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Record a completed login and return the written payload."""
    path = session_path(profile_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "handle": handle,
        "verified_at": (now or datetime.now(UTC)).isoformat(),
        **fingerprint(),
    }
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return payload


def delete_session(profile_dir: str | Path) -> bool:
    """Remove the session file; return ``True`` when one existed."""
    path = session_path(profile_dir)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


def _verified_at(session: dict[str, Any]) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(str(session["verified_at"]))
    except (KeyError, ValueError):
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def connection_status(
    profile_dir: str | Path,
    *,
    now: datetime | None = None,
    ttl: timedelta = SESSION_TTL,
) -> str:
    """Derive ``green``/``expired``/``uninitialized`` from the session file."""
    path = Path(profile_dir)
    if not path.is_dir() or not any(path.iterdir()):
        return UNINITIALIZED
    session = read_session(path)
    if session is None or not session.get("handle"):
        return UNINITIALIZED
    verified_at = _verified_at(session)
    if verified_at is None:
        return EXPIRED
    current = now or datetime.now(UTC)
    return GREEN if current - verified_at < ttl else EXPIRED
