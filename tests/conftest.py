import pytest


@pytest.fixture(scope="function")
async def db_pool():
    """Placeholder for the async DB pool the legacy runtime tests expect.

    Those tests still speak asyncpg (`pool.acquire()`), but the runtime moved
    to the SQLite façade in `autonomedia.core.database`; they yield None and
    only run when selected explicitly.
    """
    yield None
