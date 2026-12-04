import asyncio
import json

import structlog

from src.autonomedia.core.database import get_pool
from src.autonomedia.platforms.mastodon.task_handler import MastodonHandler

# Structured JSON logging
structlog.configure(processors=[structlog.processors.JSONRenderer()])
logger = structlog.get_logger()

READY_QUERY = "SELECT * FROM ideas WHERE status = 'ready_to_post'"


class PostingWorker:
    def __init__(self):
        self.interval = 30  # seconds

    async def run(self):
        logger.info("executor_started")
        while True:
            await self.process_prepared_content()
            await asyncio.sleep(self.interval)

    async def process_prepared_content(self):
        pool = get_pool()
        rows = pool.execute(READY_QUERY).fetchall()

        for row in rows:
            task_id = row["id"]
            try:
                prepared_data = json.loads(row["prepared_content"])
                platforms_raw = row.get("platforms")
                platforms = (
                    json.loads(platforms_raw)
                    if platforms_raw and platforms_raw != "[]"
                    else ["mastodon"]
                )

                for platform in platforms:
                    if platform not in prepared_data:
                        continue

                    content = prepared_data[platform]

                    # Check history to prevent duplicate
                    history = pool.execute(
                        "SELECT status FROM post_history "
                        "WHERE idea_id = ? AND platform = ?",
                        (task_id, platform),
                    ).fetchone()
                    if history and history["status"] == "published":
                        logger.info(
                            "skip_duplicate",
                            task_id=task_id,
                            platform=platform,
                        )
                        continue

                    logger.info(
                        "posting_content",
                        task_id=task_id,
                        platform=platform,
                    )

                    try:
                        if platform == "mastodon":
                            handler = MastodonHandler(
                                browser_data_dir="/tmp/mastodon",
                                task_id=task_id,
                            )
                            result = await handler.post(
                                content=content,
                                options={"hashtags": [], "article_link": ""},
                            )
                            url = result.get("url", "")
                            pool.execute(
                                """
                                INSERT INTO post_history (
                                    idea_id, platform, status, published_url
                                ) VALUES (?, ?, 'published', ?)
                                ON CONFLICT (idea_id, platform)
                                DO UPDATE
                                SET status = 'published',
                                    published_url = ?,
                                    error_log = NULL
                                """,
                                (task_id, platform, url, url),
                            )
                            pool.commit()

                            logger.info(
                                "content_published",
                                task_id=task_id,
                                platform=platform,
                                result=result,
                            )
                        else:
                            logger.warning(
                                "unsupported_platform",
                                platform=platform,
                            )
                    except Exception as e:
                        logger.error(
                            "platform_posting_failed",
                            task_id=task_id,
                            platform=platform,
                            error=str(e),
                        )
                        pool.execute(
                            """
                            INSERT INTO post_history (
                                idea_id, platform, status, error_log
                            ) VALUES (?, ?, 'failed', ?)
                            ON CONFLICT (idea_id, platform)
                            DO UPDATE SET status = 'failed', error_log = ?
                            """,
                            (task_id, platform, str(e), str(e)),
                        )
                        pool.commit()
                        raise e

                pool.execute(
                    "UPDATE ideas SET status = 'published' WHERE id = ?",
                    (task_id,),
                )
                pool.commit()

            except Exception as e:
                logger.error("posting_failed", task_id=task_id, error=str(e))
                pool.execute(
                    "UPDATE ideas SET status = 'failed', error_log = ? WHERE id = ?",
                    (str(e), task_id),
                )
                pool.commit()


if __name__ == "__main__":
    worker = PostingWorker()
    try:
        asyncio.run(worker.run())
    except KeyboardInterrupt:
        logger.info("executor_stopped")
