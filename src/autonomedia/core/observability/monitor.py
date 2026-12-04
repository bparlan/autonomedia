import logging

from src.autonomedia.core.database import get_pool
from src.autonomedia.core.observability.telegram import notifier

logger = logging.getLogger("passive_health_monitor")


class PassiveHealthMonitor:
    FAILURE_THRESHOLD = 3

    @classmethod
    async def run(cls):
        pool = get_pool()
        platforms = [
            "mastodon",
            "x",
            "linkedin",
            "bluesky",
            "threads",
            "facebook_pages",
        ]

        for platform in platforms:
            # 1. Fetch old status
            cursor = pool.execute(
                "SELECT status FROM platform_health WHERE platform_name = ?",
                (platform,),
            )
            old_row = cursor.fetchone()
            old_status = old_row["status"] if old_row else "uninitialized"

            # 2. Determine new status
            cursor = pool.execute(
                """
                SELECT status FROM post_history
                WHERE platform = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (platform, cls.FAILURE_THRESHOLD),
            )
            history = cursor.fetchall()

            if not history:
                status = "uninitialized"
            elif len(history) >= cls.FAILURE_THRESHOLD and all(
                h["status"] == "failed" for h in history
            ):
                status = "unhealthy"
            else:
                status = "healthy"

            # 3. Update DB and notify on transition
            if status != old_status:
                pool.execute(
                    """
                    INSERT INTO platform_health (platform_name, status, last_check)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT (platform_name) DO UPDATE
                    SET status = EXCLUDED.status, last_check = EXCLUDED.last_check
                    """,
                    (platform, status),
                )
                pool.commit()

                if status == "unhealthy":
                    await notifier.notify(
                        f"⚠️ Platform *{platform}* is UNHEALTHY! 3+ failures detected."
                    )
                elif status == "healthy":
                    await notifier.notify(
                        f"✅ Platform *{platform}* is back to HEALTHY."
                    )


if __name__ == "__main__":
    import asyncio

    asyncio.run(PassiveHealthMonitor.run())
