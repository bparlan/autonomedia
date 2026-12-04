import csv
import json
import re
import sys
import uuid
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from src.autonomedia.core.database import get_pool, init_db


def ingest_csv(csv_path: Path):
    if not csv_path.exists():
        return

    init_db()
    conn = get_pool()

    conn.execute("DROP TABLE IF EXISTS ideas;")
    conn.executescript("""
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
            error_log TEXT,
            metadata TEXT DEFAULT '{}',
            verification_status TEXT DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            cooldown_hours REAL DEFAULT 168
        );
    """)

    with open(csv_path, encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            if not row.get('post_text'):
                continue

            post_text = row['post_text']
            url_match = re.search(r'(https?://[^\s]+)', post_text)
            link_url = url_match.group(1) if url_match else ""

            hashtags = list(set(re.findall(r'#(\w+)', post_text)))
            hashtags_formatted = [f"#{t}" for t in hashtags]

            mentions_list = list(set(re.findall(r'@(\w+)', post_text)))
            mentions = {}
            if mentions_list:
                mentions["default"] = [f"@{m}" for m in mentions_list]

            source_idea = re.sub(r'⬇\s*https?://[^\s]+', '', post_text).strip()

            conn.execute("""
                INSERT INTO ideas (
                    id, topic, type, status, source_idea, link_url, hashtags, mentions
                )
                VALUES (?, ?, 'idea', 'pending_rewrite', ?, ?, ?, ?)
            """, (
                str(uuid.uuid4()),
                source_idea[:50],  # Use first 50 chars as topic
                source_idea,
                link_url,
                json.dumps(hashtags_formatted),
                json.dumps(mentions)
            ))
    conn.commit()


if __name__ == "__main__":
    csv_file = Path("docs/autonomedia-db-content-1.csv")
    ingest_csv(csv_file)
