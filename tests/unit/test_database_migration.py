import sqlite3

import pytest

from autonomedia.core.database import (
    close_connection,
    get_post_history,
    init_db,
    record_post,
)
from scripts.db.migration_001 import migrate


def test_fresh_db_has_duration_and_status_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "test.db"))

    conn = init_db()
    columns = {row[1] for row in conn.execute("PRAGMA table_info(ideas);")}
    close_connection()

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


@pytest.mark.parametrize("legacy_unique", [False, True])
def test_init_db_adds_evidence_columns_without_losing_history(
    tmp_path, monkeypatch, legacy_unique
):
    """A pre-evidence ``post_history`` is upgraded in place, rows intact."""
    db_file = tmp_path / "legacy-history.db"
    conn = sqlite3.connect(str(db_file))
    unique = ",\n            UNIQUE (idea_id, platform)" if legacy_unique else ""
    conn.execute(
        f"""
        CREATE TABLE post_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            idea_id TEXT NOT NULL,
            platform TEXT NOT NULL,
            status TEXT NOT NULL,
            error_log TEXT,
            published_url TEXT,
            execution_duration REAL,
            last_posted_at TIMESTAMP,
            content_id TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP{unique}
        )
        """
    )
    conn.execute(
        "INSERT INTO post_history (idea_id, platform, status, error_log) "
        "VALUES ('idea-1', 'mastodon', 'posted', 'kept')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(db_file))
    close_connection()
    conn = init_db()

    columns = {row[1] for row in conn.execute("PRAGMA table_info(post_history)")}
    preserved = get_post_history("idea-1")[0]

    assert {"observed_text", "evidence_path"} <= columns
    assert (
        preserved["platform"],
        preserved["status"],
        preserved["error_log"],
        preserved["observed_text"],
        preserved["evidence_path"],
    ) == ("mastodon", "posted", "kept", None, None)

    record_post(
        "idea-1",
        "mastodon",
        success=True,
        content_id="draft-1",
        observed_text="typed text",
        evidence_path="storage/screenshots/shot.png",
    )
    newest = get_post_history("idea-1")[0]
    close_connection()

    assert (newest["observed_text"], newest["evidence_path"]) == (
        "typed text",
        "storage/screenshots/shot.png",
    )
    assert newest["idea_id"] == "idea-1"
