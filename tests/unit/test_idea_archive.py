"""P3.3: archive instead of delete (plan D9).

An archived idea keeps every draft and every posting-history row; it leaves
the Ideas list, the queue and recurring compliance, and comes back whole.
Nothing deletes an idea any more.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from autonomedia import stats
from autonomedia.core import events
from autonomedia.core.database import (
    approve_content,
    archive_idea,
    claim_content_for_publish,
    close_connection,
    finish_publish_attempt,
    get_contents,
    get_ideas_by_status,
    get_post_history,
    init_db,
    save_content,
    store_idea,
    unarchive_idea,
)
from autonomedia.core.idea_kind import RECURRING
from autonomedia.core.status import PUBLISHED
from autonomedia.web.main import app


@pytest.fixture
def db(tmp_path, monkeypatch):
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "archive.db"))
    init_db()
    try:
        yield
    finally:
        close_connection()


def published_idea() -> str:
    idea_id = store_idea("Kept", "Base.", ["mastodon"], kind=RECURRING)
    content_id = save_content(idea_id, "mastodon", "Body.")["id"]
    approve_content(content_id)
    attempt_id = claim_content_for_publish(content_id)
    assert attempt_id is not None
    finish_publish_attempt(attempt_id, content_id, PUBLISHED, url="https://m/@o/1")
    return idea_id


def test_archiving_keeps_drafts_and_history_and_hides_the_idea(db):
    idea_id = published_idea()

    archived = archive_idea(idea_id)

    assert archived is not None and archived["archived_at"]
    assert len(get_contents(idea_id)) == 1
    assert len(get_post_history(idea_id)) == 1
    assert idea_id not in {i["id"] for i in get_ideas_by_status(None)}
    assert [i["id"] for i in get_ideas_by_status(None, archived=True)] == [idea_id]
    assert events.latest("idea.archived")["idea_id"] == idea_id


def test_archiving_twice_keeps_the_first_time_and_unarchive_brings_it_back(db):
    idea_id = published_idea()
    first = archive_idea(idea_id)["archived_at"]
    assert archive_idea(idea_id)["archived_at"] == first

    back = unarchive_idea(idea_id)

    assert back is not None and back["archived_at"] is None
    assert idea_id in {i["id"] for i in get_ideas_by_status(None)}
    assert events.latest("idea.unarchived")["idea_id"] == idea_id
    assert archive_idea("missing") is None and unarchive_idea("missing") is None


def test_an_archived_recurring_idea_is_not_overdue(db):
    idea_id = store_idea("Due", "Base.", ["mastodon"], kind=RECURRING)
    assert [r["idea_id"] for r in stats.collect()["recurring"]["overdue"]] == [idea_id]
    archive_idea(idea_id)
    assert stats.collect()["recurring"]["overdue"] == []


def test_the_api_archives_unarchives_and_no_longer_deletes(db):
    idea_id = published_idea()
    client = TestClient(app)

    assert client.delete(f"/api/ideas/{idea_id}").status_code in {404, 405}
    archived = client.post(f"/api/ideas/{idea_id}/archive")
    assert archived.status_code == 200 and archived.json()["archived_at"]
    assert idea_id not in {i["id"] for i in client.get("/api/ideas").json()}
    listed = client.get("/api/ideas?archived=true").json()
    assert [i["id"] for i in listed] == [idea_id]
    assert listed[0]["contents"][0]["state"] == "archived"

    back = client.post(f"/api/ideas/{idea_id}/unarchive")
    assert back.status_code == 200 and back.json()["archived_at"] is None
    assert client.post("/api/ideas/nope/archive").status_code == 404
    assert client.post("/api/ideas/nope/unarchive").status_code == 404
    assert len(get_post_history(idea_id)) == 1


def test_the_cli_archives_and_undoes(db, capsys, monkeypatch):
    from autonomedia.cli import main as cli_main
    from autonomedia.cli.main import main

    # main() reads the operator's .env into the environment; keep it out.
    monkeypatch.setattr(cli_main, "load_settings", lambda: None)
    idea_id = published_idea()

    main(["archive", idea_id])
    main(["archive", idea_id, "--undo"])

    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(f"{idea_id}: archived at ")
    assert out[1] == f"{idea_id}: back from the archive"
    with pytest.raises(SystemExit, match="not found"):
        main(["archive", "missing"])
