"""One content state (plan D1): the rail, queue and API read only this.

Main line::

    draft → approved → eligible → published → used

Side states: ``paused``, ``needs_review``, ``failed``, ``archived``.

``content_state()`` is pure: it reads facts already on a content row (the
columns :data:`autonomedia.core.database.CONTENT_FACT_COLUMNS` selects) plus
two facts decided elsewhere:

* ``eligible``: the scheduler found no blocker for the row right now. The
  scheduler mode is a global switch, not a content fact, so a dry or off
  scheduler does not make a row less eligible.
* ``spent``: the published variant may not post again (plan P3.3 decides it;
  until then nothing is spent, so ``used`` is not reached yet).

Precedence, highest first: archived (a newer spec superseded the row), paused
(content, idea or platform), draft (not approved), the last attempt's
problem (needs_review, then failed), used, published, eligible, approved.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

DRAFT: Final = "draft"
APPROVED: Final = "approved"
ELIGIBLE: Final = "eligible"
PUBLISHED: Final = "published"
USED: Final = "used"
PAUSED: Final = "paused"
NEEDS_REVIEW: Final = "needs_review"
FAILED: Final = "failed"
ARCHIVED: Final = "archived"

MAIN_LINE: tuple[str, ...] = (DRAFT, APPROVED, ELIGIBLE, PUBLISHED, USED)
SIDE_STATES: tuple[str, ...] = (PAUSED, NEEDS_REVIEW, FAILED, ARCHIVED)
STATES: tuple[str, ...] = MAIN_LINE + SIDE_STATES

# States of an approved, unpaused row: what "approved" counts mean.
APPROVED_STATES = frozenset({APPROVED, ELIGIBLE, PUBLISHED, USED, NEEDS_REVIEW, FAILED})

# post_history statuses of a last attempt that end in the failed state.
_FAILED_ATTEMPTS = frozenset({"failed", "needs_auth", "interrupted"})


def content_state(
    row: Mapping[str, Any], *, eligible: bool = False, spent: bool = False
) -> str:
    """The one state of a content row; see the module docstring."""
    if row.get("is_latest") is False:
        return ARCHIVED
    if (
        row.get("paused_at")
        or row.get("idea_paused_at")
        or row.get("platform_paused_at")
    ):
        return PAUSED
    if not row.get("approved_at"):
        return DRAFT
    last = row.get("last_attempt_status")
    if last == NEEDS_REVIEW:
        return NEEDS_REVIEW
    if last in _FAILED_ATTEMPTS:
        return FAILED
    if int(row.get("published_count") or 0) > 0:
        return USED if spent else PUBLISHED
    return ELIGIBLE if eligible else APPROVED


__all__ = [
    "APPROVED",
    "APPROVED_STATES",
    "ARCHIVED",
    "DRAFT",
    "ELIGIBLE",
    "FAILED",
    "MAIN_LINE",
    "NEEDS_REVIEW",
    "PAUSED",
    "PUBLISHED",
    "SIDE_STATES",
    "STATES",
    "USED",
    "content_state",
]
