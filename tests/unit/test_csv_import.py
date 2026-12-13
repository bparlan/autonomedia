"""CSV import contract: derived fields, skips and idempotence."""

from __future__ import annotations

import csv
import json

import pytest

from autonomedia.core import database
from autonomedia.core.database import get_ideas_by_status
from autonomedia.core.status import NEEDS_REVIEW, PENDING_REWRITE
from autonomedia.ingestion.csv_import import import_csv


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "library.db"))
    database.close_connection()
    database.init_db()
    yield tmp_path
    database.close_connection()


def _write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["id", "topic", "type", "post_text", "status"]
        )
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_import_derives_platforms_and_text(library):
    source = _write_csv(
        library / "ideas.csv",
        [
            {
                "id": "001",
                "topic": "A title",
                "type": "RefLink",
                "post_text": (
                    "A title\n\nRead this https://example.com/a #RefLink @friend"
                ),
                "status": "approved",
            },
            {
                "id": "002",
                "topic": "Plain",
                "type": "SelfPromotion",
                "post_text": "Plain self promotion.",
                "status": "approved",
            },
            {
                "id": "003",
                "topic": "Bleak",
                "type": "RefLink",
                "post_text": "A dystopia take #RefLink",
                "status": "approved",
            },
            {
                "id": "004",
                "topic": "Link only",
                "type": "RefLink",
                "post_text": "https://example.com/only",
                "status": "approved",
            },
            {
                "id": "005",
                "topic": "Empty",
                "type": "SelfPromotion",
                "post_text": "",
                "status": "approved",
            },
        ],
    )

    report = import_csv(source, batch_id="test-batch")

    assert report == {
        "batch_id": "test-batch",
        "total": 5,
        "inserted": 4,
        "existing": 0,
        "skipped": 1,
        "needs_review": 1,
        "bare_urls": 1,
    }

    ideas = {idea["id"]: idea for idea in get_ideas_by_status(None)}
    assert set(ideas) == {"001", "002", "003", "004"}

    first = ideas["001"]
    assert first["base_content"] == "A title\n\nRead this  #RefLink @friend"
    assert first["link_url"] == "https://example.com/a"
    assert first["platforms"] == '["mastodon", "x", "bluesky", "threads"]'
    assert first["batch_id"] == "test-batch"
    assert first["status"] == PENDING_REWRITE

    assert set(json.loads(ideas["002"]["platforms"])) == {
        "mastodon",
        "linkedin",
        "x",
        "bluesky",
        "threads",
        "facebook_pages",
    }

    assert ideas["003"]["status"] == NEEDS_REVIEW
    assert ideas["004"]["base_content"] == ""
    assert ideas["004"]["link_url"] == "https://example.com/only"
    assert ideas["004"]["topic"] == "Link only"


def test_second_import_changes_nothing(library):
    source = _write_csv(
        library / "ideas.csv",
        [
            {
                "id": "001",
                "topic": "One",
                "type": "RefLink",
                "post_text": "One https://example.com/1",
                "status": "approved",
            }
        ],
    )
    first = import_csv(source, batch_id="first")
    assert first["inserted"] == 1

    database.update_idea_status("001", "ready_to_post")
    second = import_csv(source, batch_id="second")

    assert second["inserted"] == 0
    assert second["existing"] == 1
    stored = database.get_idea("001")
    assert stored is not None
    assert stored["status"] == "ready_to_post"
    assert stored["batch_id"] == "first"


def test_dry_run_writes_nothing(library):
    source = _write_csv(
        library / "ideas.csv",
        [
            {
                "id": "001",
                "topic": "One",
                "type": "RefLink",
                "post_text": "One",
                "status": "approved",
            }
        ],
    )

    report = import_csv(source, dry_run=True)

    assert report["inserted"] == 0
    assert get_ideas_by_status(None) == []


def test_blank_export_id_is_derived_from_the_post(library):
    rows = [
        {
            "id": "",
            "topic": "No id",
            "type": "RefLink",
            "post_text": "Some text https://example.com/x",
            "status": "approved",
        },
        {
            "id": "030",
            "topic": "Empty",
            "type": "SelfPromotion",
            "post_text": "",
            "status": "approved",
        },
    ]
    source = _write_csv(library / "ideas.csv", rows)

    report = import_csv(source, batch_id="export")

    assert report["inserted"] == 1
    assert report["skipped"] == 1
    stored = database.get_ideas_by_status(None)
    assert len(stored) == 1
    assert stored[0]["id"].startswith("csv-")
    assert stored[0]["link_url"] == "https://example.com/x"

    again = import_csv(source, batch_id="export")

    assert again["existing"] == 1
    assert again["inserted"] == 0
