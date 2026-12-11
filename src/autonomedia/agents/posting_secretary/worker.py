"""PostingSecretary worker.

Polls approved ideas, generates AI rewrites, stages prepared content.
"""

import asyncio
import json

import structlog

from src.autonomedia.ai.moderation import ModerationAdapter
from src.autonomedia.ai.rewriting.context import RewriteContext
from src.autonomedia.ai.rewriting.gemini import GeminiProvider
from src.autonomedia.content.transforms.entity_normalizer import EntityNormalizer
from src.autonomedia.core.database import get_pool, record_post
from src.autonomedia.core.status import APPROVED, PREPARED

# Structured JSON logging as per Autonomedia guidelines
structlog.configure(processors=[structlog.processors.JSONRenderer()])
logger = structlog.get_logger()


APPROVE_QUERY = (
    f"SELECT id, topic, base_content, platforms FROM ideas WHERE status = {APPROVED!r}"
)


class PostingSecretary:
    def __init__(self):
        self.provider = GeminiProvider()
        self.normalizer = EntityNormalizer()
        self.interval = 30  # seconds

    async def run(self):
        logger.info("secretary_started", interval=self.interval)
        while True:
            await self.process_new_ideas()
            await self.process_verified_content()
            await asyncio.sleep(self.interval)

    async def process_new_ideas(self):
        pool = get_pool()
        rows = pool.execute(APPROVE_QUERY).fetchall()

        for row in rows:
            idea_id = row["id"]
            topic = row["topic"]
            base_content = row["base_content"]
            platforms = json.loads(row["platforms"] or "[]")

            for platform in platforms:
                context = RewriteContext(source_idea=base_content, platform=platform)
                try:
                    rewrite = await self.provider.rewrite(
                        context, f"Rewrite '{topic}' for {platform}"
                    )
                    normalized = self.normalizer.normalize_text(rewrite, platform)
                    ModerationAdapter.validate(platform, normalized)

                    pool.execute(
                        f"UPDATE ideas SET status = {PREPARED!r}"
                        f" WHERE id = ? AND status = {APPROVED!r}",
                        (idea_id,),
                    )
                    pool.commit()
                    record_post(
                        idea_id,
                        platform,
                        success=False,
                        error="staged_prepared",
                        url=None,
                    )
                    logger.info(
                        "idea_prepared",
                        idea_id=idea_id,
                        platform=platform,
                    )
                except Exception as e:
                    logger.error(
                        "idea_rewrite_failed",
                        idea_id=idea_id,
                        platform=platform,
                        error=str(e),
                    )

    async def process_verified_content(self):
        pass


if __name__ == "__main__":
    secretary = PostingSecretary()
    try:
        asyncio.run(secretary.run())
    except KeyboardInterrupt:
        logger.info("secretary_stopped")
