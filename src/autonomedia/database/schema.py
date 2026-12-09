"""Schema DDL for the Autonomedia database (SQLite compatible)."""

INIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS ideas (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'idea',
    status TEXT NOT NULL DEFAULT 'pending_rewrite',
    base_content TEXT,
    source_idea TEXT,
    link_url TEXT,
    batch_id TEXT,
    hashtags TEXT DEFAULT '[]',
    mentions TEXT DEFAULT '{}',
    ai_rewrites TEXT DEFAULT '[]',
    prepared_content TEXT DEFAULT '{}',
    platforms TEXT DEFAULT '[]',
    scheduled_at TIMESTAMP,
    attempt_count INTEGER DEFAULT 0, 
    last_attempt_at TIMESTAMP, 
    execution_duration REAL, 
    error_log TEXT,
    metadata TEXT DEFAULT '{}',
    verification_status TEXT DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    cooldown_hours REAL DEFAULT 168
);

CREATE TABLE IF NOT EXISTS post_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    status TEXT NOT NULL,
    error_log TEXT,
    published_url TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (idea_id, platform)
);

CREATE TABLE IF NOT EXISTS platform_health (
    platform_name TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'healthy',
    last_check TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    failure_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS platforms (
    name TEXT PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    is_paused INTEGER NOT NULL DEFAULT 0,
    last_checked TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS posting_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id TEXT,
    platform TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    screenshot_path TEXT,
    error_log TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
"""
