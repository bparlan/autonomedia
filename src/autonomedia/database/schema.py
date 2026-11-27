"""Schema DDL for the Autonomedia database.

Executed by init_db() in src/autonomedia/core/database.py.
"""

INIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS content (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'idea',
    status TEXT NOT NULL DEFAULT 'pending_rewrite',
    base_content TEXT,
    source_idea TEXT,
    link_url TEXT,
    batch_id TEXT,
    hashtags JSONB DEFAULT '[]',
    mentions JSONB DEFAULT '{}',
    ai_rewrites JSONB DEFAULT '[]',
    prepared_content JSONB DEFAULT '{}',
    platforms JSONB DEFAULT '[]',
    scheduled_at TIMESTAMP WITH TIME ZONE,
    error_log TEXT,
    metadata JSONB DEFAULT '{}',
    verification_status JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    cooldown_hours FLOAT DEFAULT 168
);
CREATE TABLE IF NOT EXISTS post_history (
    id SERIAL PRIMARY KEY,
    content_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    status TEXT NOT NULL,
    error_log TEXT,
    published_url TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (content_id, platform)
);
CREATE TABLE IF NOT EXISTS platform_health (
    platform_name TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'healthy',
    last_check TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    failure_count INTEGER DEFAULT 0
);
"""
