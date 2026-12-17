"""Attach the one content state (plan D1) to rows the API and rail return.

``core/content_state.content_state()`` decides; this module only supplies the
fact it cannot read from a row, eligibility, from the scheduler's own view,
so the queue and every other surface agree.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from autonomedia.core.content_state import STATES, content_state
from autonomedia.scheduler import schedule_view


def eligible_ids(view: dict[str, Any] | None = None) -> set[str]:
    """Content ids the scheduler finds no blocker for right now."""
    rows = (view or schedule_view())["rows"]
    return {row["content_id"] for row in rows if row["eligible"]}


def apply_states(
    rows: Iterable[dict[str, Any]], eligible: set[str]
) -> list[dict[str, Any]]:
    """Each row with its ``state``, given the eligible ids; pure."""
    return [
        {**row, "state": content_state(row, eligible=row["id"] in eligible)}
        for row in rows
    ]


def with_states(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each row with its ``state``; one scheduler read for the whole batch."""
    listed = list(rows)
    return apply_states(listed, eligible_ids() if listed else set())


def filter_state(rows: list[dict[str, Any]], state: str | None) -> list[dict[str, Any]]:
    """Keep the rows in one state; ``None`` keeps all."""
    if state is None:
        return rows
    if state not in STATES:
        raise ValueError(f"unknown content state {state!r}; expected one of {STATES}")
    return [row for row in rows if row["state"] == state]


__all__ = ["apply_states", "eligible_ids", "filter_state", "with_states"]
