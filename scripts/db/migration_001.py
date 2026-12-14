import sqlite3


def migrate(conn: sqlite3.Connection) -> None:
    """Add duration/cooldown fields to ideas if missing (idempotent)."""
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(ideas);")
    existing_columns = {row[1] for row in cursor.fetchall()}

    new_columns = {
        "last_posted_at": "TIMESTAMP",
        "duration_days": "INTEGER DEFAULT NULL",
        "post_count": "INTEGER DEFAULT 0",
    }

    for col_name, col_type in new_columns.items():
        if col_name not in existing_columns:
            conn.execute(f"ALTER TABLE ideas ADD COLUMN {col_name} {col_type}")

    conn.commit()


if __name__ == "__main__":
    from autonomedia.core.config import load_settings, settings

    load_settings()
    conn = sqlite3.connect(settings.db_path)
    migrate(conn)
    conn.close()
