import sqlite3

from scripts.db.migration_001 import migrate
from src.autonomedia.core.database import DatabaseClient, init_db


def test_fresh_db_has_duration_and_status_fields(tmp_path):
    db_file = tmp_path / "test.db"
    DatabaseClient.close()
    DatabaseClient._conn = sqlite3.connect(str(db_file), check_same_thread=False)
    DatabaseClient._conn.row_factory = sqlite3.Row

    conn = init_db()
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(ideas);")
    columns = {row[1] for row in cursor.fetchall()}
    DatabaseClient.close()

    assert "last_posted_at" in columns
    assert "duration_days" in columns
    assert "post_count" in columns


def test_migration_adds_fields_to_legacy_db(tmp_path):
    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """
        CREATE TABLE ideas (
            id TEXT PRIMARY KEY,
            topic TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending_rewrite'
        )
        """
    )
    conn.commit()
    conn.close()

    conn = sqlite3.connect(str(db_file))
    migrate(conn)

    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(ideas);")
    columns = {row[1] for row in cursor.fetchall()}

    migrate(conn)
    conn.close()

    assert "last_posted_at" in columns
    assert "duration_days" in columns
    assert "post_count" in columns
