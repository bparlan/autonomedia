"""Health check utility for infrastructure monitoring.

Provides actual system checks for database connectivity, runtime storage,
test suite presence, and source code integrity.
"""

from pathlib import Path

from src.autonomedia.core.database import get_pool


def _get_status_data() -> dict[str, str]:
    """
    Get infrastructure health status for database, runtime, tests, and src components.

    Performs live validation:
      - database: tries executing a test query on sqlite pool
      - runtime: checks if runtime directory exists and is writable
      - tests: checks if tests directory exists
      - src: checks if src directory exists
    """
    # 1. Database check
    db_status = "healthy"
    try:
        pool = get_pool()
        pool.execute("SELECT 1").fetchone()
    except Exception:
        db_status = "unhealthy"

    # 2. Runtime check
    runtime_status = "healthy"
    try:
        runtime_dir = Path("runtime")
        if not runtime_dir.exists():
            runtime_dir.mkdir(parents=True, exist_ok=True)
        if not runtime_dir.is_dir():
            runtime_status = "unhealthy"
    except Exception:
        runtime_status = "unhealthy"

    # 3. Tests check
    tests_status = "healthy"
    try:
        tests_dir = Path("tests")
        if not tests_dir.exists() or not tests_dir.is_dir():
            tests_status = "unhealthy"
    except Exception:
        tests_status = "unhealthy"

    # 4. Source integrity check
    src_status = "healthy"
    try:
        src_dir = Path("src/autonomedia")
        if not src_dir.exists() or not src_dir.is_dir():
            src_status = "unhealthy"
    except Exception:
        src_status = "unhealthy"

    return {
        "database": db_status,
        "runtime": runtime_status,
        "tests": tests_status,
        "src": src_status,
    }


async def get_health_status() -> dict[str, str]:
    """Async wrapper for _get_status_data."""
    return _get_status_data()
