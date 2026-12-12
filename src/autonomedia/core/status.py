"""Canonical status values for the Autonomedia posting pipeline.

Single source of truth so every module agrees on idea and platform statuses,
preventing subtle bugs from diverging string literals.

Idea lifecycle:
    pending_rewrite → needs_review → ready_to_post → publishing → published
                                    ↳ failed / needs_auth / missed (parked)

Legacy statuses ``rewriting``, ``prepared``, ``posted`` and ``approved`` stay in
the vocabulary for older rows; no new code path writes them.

Platform health statuses:
    healthy ↔ unhealthy; halted on repeated failure; uninitialized until first check.
"""

# --- Idea statuses ---------------------------------------------------------
PENDING_REWRITE = "pending_rewrite"
REWRITING = "rewriting"
PREPARED = "prepared"
READY_TO_POST = "ready_to_post"
PUBLISHING = "publishing"
POSTED = "posted"
APPROVED = "approved"
PUBLISHED = "published"
NEEDS_REVIEW = "needs_review"
NEEDS_AUTH = "needs_auth"
MISSED = "missed"
FAILED = "failed"

ALL_IDEA_STATUSES = (
    PENDING_REWRITE,
    REWRITING,
    PREPARED,
    READY_TO_POST,
    PUBLISHING,
    POSTED,
    APPROVED,
    PUBLISHED,
    NEEDS_REVIEW,
    NEEDS_AUTH,
    MISSED,
    FAILED,
)

# --- Post-attempt statuses (post_history.status) ---------------------------
ATTEMPTING = "attempting"
COMPOSED = "composed"

# --- Connection statuses ---------------------------------------------------
GREEN = "green"
EXPIRED = "expired"

# --- Health section statuses ----------------------------------------------
OK = "ok"
MISSING = "missing"
UNKNOWN = "unknown"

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
    "PUBLISHING",
    "POSTED",
    "APPROVED",
    "PUBLISHED",
    "NEEDS_REVIEW",
    "NEEDS_AUTH",
    "MISSED",
    "FAILED",
    "ALL_IDEA_STATUSES",
    "ATTEMPTING",
    "COMPOSED",
    "HEALTHY",
    "UNHEALTHY",
    "HALTED",
    "UNINITIALIZED",
    "GREEN",
    "EXPIRED",
    "OK",
    "MISSING",
    "UNKNOWN",
]
