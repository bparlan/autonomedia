"""P3.1: idea kinds (plan D2) and the longest gap of a recurring idea.

``one_shot`` (default) promises nothing; ``recurring`` must appear on every
platform it targets at least once per ``max_gap_days``, or the
``recurring_max_gap_days`` setting when the idea sets none. Migration v3
makes the exporter's ``RefLink`` and ``SelfPromotion`` ideas recurring.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from autonomedia.core import events, migrations
from autonomedia.core.config import registry, settings
from autonomedia.core.database import (
    close_connection,
    get_idea,
    get_pool,
    init_db,
    set_idea_kind,
    store_idea,
    upsert_imported_idea,
)
from autonomedia.core.idea_kind import (
    KINDS,
    ONE_SHOT,
    RECURRING,
    effective_max_gap_days,
    kind_for_type,
)
from autonomedia.web.main import app
from autonomedia.web.routers.ideas import IdeaCreate, IdeaKind


@pytest.fixture
def db(tmp_path, monkeypatch):
    close_connection()
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "kinds.db"))
    init_db()
    try:
        yield tmp_path / "kinds.db"
    finally:
        close_connection()


# --- migration v3 -----------------------------------------------------------------
def _v2_database(path: Path) -> None:
    """A database exactly at schema v2, holding one idea of each exporter type."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    for migration in migrations.MIGRATIONS[:2]:
        migration.apply(conn)
    for idea_id, idea_type in (
        ("ref", "RefLink"),
        ("promo", "SelfPromotion"),
        ("plain", "idea"),
        ("teach", "Teaching"),
    ):
        conn.execute(
            "INSERT INTO ideas (id, topic, type) VALUES (?, ?, ?)",
            (idea_id, idea_id, idea_type),
        )
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()


def test_v3_makes_reflink_and_selfpromotion_recurring_and_records_it(
    tmp_path, monkeypatch
):
    close_connection()
    path = tmp_path / "v2.db"
    _v2_database(path)
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(path))
    try:
        init_db()
        kinds = {
            row["id"]: (row["kind"], row["max_gap_days"])
            for row in get_pool().execute("SELECT id, kind, max_gap_days FROM ideas")
        }
        migrated = events.latest("schema.migrated")
    finally:
        close_connection()

    assert kinds == {
        "ref": (RECURRING, None),
        "promo": (RECURRING, None),
        "plain": (ONE_SHOT, None),
        "teach": (ONE_SHOT, None),
    }
    assert migrated is not None
    assert migrated["data"]["version"] == 3
    assert migrated["data"]["recurring"] == 2
    # It ran on data, so it was backed up first.
    assert list((tmp_path / "backups").glob("*pre-migrate-v2-*.db"))


def test_a_rerun_of_v3_keeps_the_operators_kinds(db):
    idea_id = store_idea("Ref", "Body.", ["mastodon"])
    get_pool().execute("UPDATE ideas SET type = 'RefLink' WHERE id = ?", (idea_id,))
    get_pool().commit()  # an operator kept this RefLink one-shot
    get_pool().execute("PRAGMA user_version = 2")

    assert migrations.migrate(get_pool()) == list(range(3, migrations.LATEST + 1))
    assert get_idea(idea_id)["kind"] == ONE_SHOT


def test_the_schema_refuses_an_unknown_kind_and_a_non_positive_gap(db):
    idea_id = store_idea("Topic", "Body.", ["mastodon"])
    for column, value in (("kind", "weekly"), ("max_gap_days", 0)):
        with pytest.raises(sqlite3.IntegrityError):
            get_pool().execute(
                f"UPDATE ideas SET {column} = ? WHERE id = ?", (value, idea_id)
            )


# --- the model --------------------------------------------------------------------
def test_a_new_idea_is_one_shot_with_no_gap(db):
    idea = get_idea(store_idea("Topic", "Body.", ["mastodon"]))
    assert (idea["kind"], idea["max_gap_days"]) == (ONE_SHOT, None)
    assert effective_max_gap_days(idea) is None


def test_a_recurring_idea_follows_the_setting_until_it_sets_its_own_gap(db):
    idea_id = store_idea("Topic", "Body.", ["mastodon"], kind=RECURRING)
    assert effective_max_gap_days(get_idea(idea_id)) == 30.0
    registry.save({"recurring_max_gap_days": 21})
    assert effective_max_gap_days(get_idea(idea_id)) == 21.0

    own = set_idea_kind(idea_id, RECURRING, 7)
    assert own is not None and effective_max_gap_days(own) == 7.0

    kept = set_idea_kind(idea_id, RECURRING)  # gap omitted: kept
    assert kept is not None and kept["max_gap_days"] == 7.0

    cleared = set_idea_kind(idea_id, RECURRING, None)  # None: back to the setting
    assert cleared is not None and cleared["max_gap_days"] is None
    assert effective_max_gap_days(cleared) == 21.0 == settings.recurring_max_gap_days


def test_set_idea_kind_refuses_an_unknown_kind_and_reports_a_missing_idea(db):
    with pytest.raises(ValueError, match="unknown idea kind"):
        set_idea_kind(store_idea("Topic", "Body.", ["mastodon"]), "weekly")
    assert set_idea_kind("missing", RECURRING) is None


def test_an_import_starts_reflink_and_selfpromotion_recurring(db):
    for idea_id, idea_type in (("r", "RefLink"), ("s", "SelfPromotion"), ("t", "Tip")):
        upsert_imported_idea(
            idea_id, idea_id, "Body.", ["mastodon"], idea_type=idea_type, batch_id="b"
        )
    assert [get_idea(i)["kind"] for i in ("r", "s", "t")] == [
        RECURRING,
        RECURRING,
        ONE_SHOT,
    ]
    assert kind_for_type(None) == ONE_SHOT


def test_the_api_models_accept_exactly_the_registered_kinds():
    for model in (IdeaCreate, IdeaKind):
        assert get_args(model.model_fields["kind"].annotation) == KINDS


# --- surfaces ---------------------------------------------------------------------
def test_the_api_creates_and_changes_a_kind(db):
    client = TestClient(app)
    created = client.post(
        "/api/ideas",
        json={"topic": "T", "content": "B", "kind": "recurring", "max_gap_days": 14},
    ).json()
    idea_id = created["idea_id"]
    assert (created["kind"], created["max_gap_days"]) == (RECURRING, 14)

    shown = client.post(f"/api/ideas/{idea_id}/kind", json={"kind": "recurring"})
    assert shown.status_code == 200
    assert shown.json()["max_gap_days_effective"] == 14.0  # omitted: kept

    reset = client.post(
        f"/api/ideas/{idea_id}/kind", json={"kind": "recurring", "max_gap_days": None}
    ).json()
    assert (reset["max_gap_days"], reset["max_gap_days_effective"]) == (None, 30.0)

    one_shot = client.post(f"/api/ideas/{idea_id}/kind", json={"kind": "one_shot"})
    assert one_shot.json()["max_gap_days_effective"] is None

    path = f"/api/ideas/{idea_id}/kind"
    assert client.post(path, json={"kind": "x"}).status_code == 422
    bad_gap = {"kind": "recurring", "max_gap_days": 0}
    assert client.post(path, json=bad_gap).status_code == 422
    missing = client.post("/api/ideas/nope/kind", json={"kind": "one_shot"})
    assert missing.status_code == 404


def test_the_cli_shows_and_sets_a_kind(db, capsys, monkeypatch):
    from autonomedia.cli import main as cli_main
    from autonomedia.cli.main import main

    # main() reads the operator's .env into the environment; keep it out.
    monkeypatch.setattr(cli_main, "load_settings", lambda: None)

    idea_id = store_idea("Topic", "Body.", ["mastodon"])
    main(["kind", idea_id])
    main(["kind", idea_id, "recurring", "--max-gap", "10"])
    main(["kind", idea_id, "recurring", "--default-gap"])

    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        f"{idea_id}: one_shot",
        f"{idea_id}: recurring, at least every 10 days on each platform (its own)",
        f"{idea_id}: recurring, at least every 30 days on each platform",
    ]
    with pytest.raises(SystemExit, match="not both"):
        main(["kind", idea_id, "recurring", "--max-gap", "5", "--default-gap"])
    with pytest.raises(SystemExit, match="not found"):
        main(["kind", "missing", "one_shot"])
