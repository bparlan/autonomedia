"""Canonical status values for the Autonomedia posting pipeline.

Single source of truth so every module agrees on idea and platform statuses,
preventing subtle bugs from diverging string literals.

Idea lifecycle (what the runtime writes today):
    pending_rewrite ↔ ready_to_post
A new idea starts ``pending_rewrite``; approving a platform verification sets
``ready_to_post``; clearing every verification returns it to ``pending_rewrite``.
Composing never changes an idea's status, because nothing is submitted.

Reserved vocabulary for a future review/publish recorder: ``needs_review``,
``publishing``, ``published``, ``failed``, ``needs_auth``, ``missed``.
Legacy statuses ``rewriting``, ``prepared``, ``posted`` and ``approved`` stay in
the vocabulary for older rows; no new code path writes them.

Platform health statuses:
    healthy ↔ unhealthy; halted on repeated failure; uninitialized until first check.
``planned`` marks a platform that is declared in the roster but has no
connector: it appears in the roster and the rail, and nothing writes it.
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
# A platform declared in the roster with no connector yet: listed, never operable.
PLANNED = "planned"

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
    "PLANNED",
    "GREEN",
    "EXPIRED",
    "OK",
    "MISSING",
    "UNKNOWN",
]
