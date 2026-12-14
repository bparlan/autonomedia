import sqlite3


def migrate(conn: sqlite3.Connection) -> None:
    """Add the idea-level pacing columns if missing (idempotent)."""
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(ideas);")
    existing_columns = {row[1] for row in cursor.fetchall()}

    new_columns = {
        "cooldown_hours": "REAL DEFAULT 168",
        "lifetime_days": "REAL DEFAULT NULL",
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
