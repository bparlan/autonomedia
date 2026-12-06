"""Canonical status values for the Autonomedia posting pipeline.

Single source of truth so every module agrees on idea and platform statuses,
preventing subtle bugs from diverging string literals.

Idea lifecycle:
    pending_rewrite → rewriting → prepared → ready_to_post → posted → published
                                    ↳ failed (any terminal error)

Platform health statuses:
    healthy ↔ unhealthy; halted on repeated failure; uninitialized until first check.
"""

# --- Idea statuses ---------------------------------------------------------
PENDING_REWRITE = "pending_rewrite"
REWRITING = "rewriting"
PREPARED = "prepared"
READY_TO_POST = "ready_to_post"
POSTED = "posted"
APPROVED = "approved"
PUBLISHED = "published"
FAILED = "failed"

ALL_IDEA_STATUSES = (
    PENDING_REWRITE,
    REWRITING,
    PREPARED,
    READY_TO_POST,
    POSTED,
    APPROVED,
    PUBLISHED,
    FAILED,
)

# --- Platform health statuses ---------------------------------------------
HEALTHY = "healthy"
UNHEALTHY = "unhealthy"
HALTED = "halted"
UNINITIALIZED = "uninitialized"

__all__ = [
    "PENDING_REWRITE",
    "REWRITING",
    "PREPARED",
    "READY_TO_POST",
    "POSTED",
    "APPROVED",
    "PUBLISHED",
    "FAILED",
    "ALL_IDEA_STATUSES",
    "HEALTHY",
    "UNHEALTHY",
    "HALTED",
    "UNINITIALIZED",
]
