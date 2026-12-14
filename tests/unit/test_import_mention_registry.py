"""Contract tests for the legacy mention registry import.

The registry is a seed source, never a second source of truth: an existing
brand or handle must survive a re-run untouched, and the canonical ``x``
spelling must win over the legacy ``twitter`` alias regardless of key order.
"""

from __future__ import annotations

import json

import pytest

from autonomedia.core import database
from scripts.db import import_mention_registry


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(tmp_path / "registry.db"))
    database.close_connection()
    database.init_db()
    yield
    database.close_connection()


@pytest.mark.parametrize(
    "platforms",
    [
        {"twitter": "@legacy", "x": "@canonical"},
        {"x": "@canonical", "twitter": "@legacy"},
    ],
)
def test_x_wins_over_the_twitter_alias_in_either_order(db, platforms):
    brands, handles = import_mention_registry.import_registry(
        {"entities": {"acme": {"platforms": platforms}}}
    )

    assert (brands, handles) == (1, 1)
    stored = database.get_brand("acme")
    assert stored["handles"]["x"]["username"] == "@canonical"
    assert "twitter" not in stored["handles"]


def test_reimport_writes_nothing_and_reports_exact_counts(
    db, tmp_path, monkeypatch, capsys
):
    registry = {
        "entities": {
            "Acme": {
                "display_name": "Acme Inc",
                "platforms": {
                    "mastodon": "@acme",
                    "twitter": "@acme_legacy",
                    "x": "@acme_x",
                },
            }
        }
    }
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(registry), encoding="utf-8")
    monkeypatch.setattr(import_mention_registry, "REGISTRY_PATH", path)

    assert import_mention_registry.main() == 0
    assert capsys.readouterr().out == "imported=1 handles=2\n"

    assert import_mention_registry.main() == 0
    assert capsys.readouterr().out == "imported=0 handles=0\n"

    stored = database.get_brand("Acme")
    assert stored["display_name"] == "Acme Inc"
    assert stored["handles"]["x"]["username"] == "@acme_x"
    assert sorted(stored["handles"]) == ["mastodon", "x"]
