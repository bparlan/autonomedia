"""Numbered schema migrations, recorded in ``PRAGMA user_version``.

Rules for changing the schema:

1. Never edit a released migration. Append ``Migration(LATEST + 1, ...)``.
2. Write ``tests/fixtures/schema/v<new>.sql`` from a fresh database; the
   snapshot test compares the fresh schema to it.
3. A database that already holds data is backed up, and the backup verified,
   before the first pending migration runs.

Version 1 is the baseline: the schema as every install had it before
versioning, built by the idempotent ``INIT_SCHEMA`` plus the legacy in-place
upgrades. Existing databases (``user_version`` 0) pass through it unchanged
in content and are stamped 1.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("autonomedia.migrations")


class SchemaTooNew(RuntimeError):
    """The database was migrated by newer code; refuse rather than corrupt it."""


@dataclass(frozen=True)
class Migration:
    version: int
    summary: str
    apply: Callable[[sqlite3.Connection], None]


def _v1_baseline(conn: sqlite3.Connection) -> None:
    from autonomedia.core import database  # local: database imports this module

    conn.executescript(database.INIT_SCHEMA)
    database._migrate_schema(conn)


def _v2_events(conn: sqlite3.Connection) -> None:
    """Add the event log; drop ``posting_logs``, which nothing ever wrote.

    Its rows, if any install has some, are carried over as ``legacy`` data on
    a ``schema.migrated`` event rather than silently lost.
    """
    from autonomedia.core import events  # local: keep this module import-light

    conn.executescript(events.SCHEMA)
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    legacy: list[dict[str, Any]] = []
    if "posting_logs" in tables:
        cursor = conn.execute("SELECT * FROM posting_logs ORDER BY id")
        names = [column[0] for column in cursor.description]
        legacy = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        conn.execute("DROP TABLE posting_logs")
    data: dict[str, Any] = {"version": 2, "summary": "event log"}
    if legacy:
        data["posting_logs"] = legacy
    events.insert(conn, "schema.migrated", **data)


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "baseline schema (pre-versioning installs)", _v1_baseline),
    Migration(2, "events table replaces posting_logs", _v2_events),
)
LATEST = MIGRATIONS[-1].version


def current_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _holds_data(conn: sqlite3.Connection) -> bool:
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    return any(
        conn.execute(f"SELECT EXISTS(SELECT 1 FROM {table})").fetchone()[0]
        for table in ("ideas", "contents", "brands", "post_history")
        if table in tables
    )


def migrate(conn: sqlite3.Connection) -> list[int]:
    """Apply every pending migration in order; return the versions applied.

    The caller holds the database lock. A no-op when already at ``LATEST``,
    so calling it on every request costs one pragma read.
    """
    current = current_version(conn)
    if current > LATEST:
        raise SchemaTooNew(
            f"database is at schema v{current}, this code knows up to v{LATEST}; "
            "update Autonomedia or restore an older backup"
        )
    pending = [m for m in MIGRATIONS if m.version > current]
    if not pending:
        return []
    if _holds_data(conn):
        from autonomedia.core import backup  # local: backup imports database

        backup.create(f"pre-migrate-v{current}-v{LATEST}")
    for migration in pending:
        migration.apply(conn)
        conn.execute(f"PRAGMA user_version = {migration.version}")
        conn.commit()
        logger.info(
            "schema migrated",
            extra={"version": migration.version, "summary": migration.summary},
        )
    return [m.version for m in pending]
