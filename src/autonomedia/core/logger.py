"""Log posting events to post_history (SQLite edition)."""

from src.autonomedia.core.database import get_pool


def log_post_event(
    idea_id: str,
    platform: str,
    status: str,
    error_log: str | None = None,
    published_url: str | None = None,
    duration: float | None = None,
):
    pool = get_pool()
    pool.execute(
        """
        INSERT INTO post_history (
            idea_id, platform, status,
            error_log, published_url, execution_duration
        )
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (idea_id, platform) DO UPDATE
        SET
            status = EXCLUDED.status,
            error_log = EXCLUDED.error_log,
            published_url = EXCLUDED.published_url,
            execution_duration = EXCLUDED.execution_duration,
            created_at = CURRENT_TIMESTAMP
    """,
        (
            idea_id,
            platform,
            status,
            error_log,
            published_url,
            duration,
        ),
    )
    pool.commit()
