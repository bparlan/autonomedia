"""Connection pool management for the Autonomedia database."""

import os

import asyncpg

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://bparlan@localhost:5432/autonomedia"
)


class DatabaseClient:
    _pool: asyncpg.Pool | None = None

    @classmethod
    async def get_pool(cls) -> asyncpg.Pool:
        if cls._pool is None:
            cls._pool = await asyncpg.create_pool(DATABASE_URL)
        return cls._pool

    @classmethod
    async def close(cls) -> None:
        if cls._pool is not None:
            await cls._pool.close()
            cls._pool = None


async def get_pool() -> asyncpg.Pool:
    return await DatabaseClient.get_pool()
