"""Single-source version contract (M18S1).

``autonomedia.__version__`` is the one place a version is declared: pyproject
resolves it dynamically instead of hardcoding one, the changelog announces it,
and ``/api/health`` reports it.
"""

import re
import tomllib
from pathlib import Path

import autonomedia
from autonomedia.web.routers import health

ROOT = Path(__file__).resolve().parents[2]

_SEMVER = re.compile(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?")
_CHANGELOG_RELEASE = re.compile(r"^## \[(\d+\.\d+\.\d+[^\]]*)\]", re.MULTILINE)


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())


def test_package_version_is_semver():
    assert _SEMVER.fullmatch(autonomedia.__version__)


def test_pyproject_resolves_the_version_dynamically():
    pyproject = _pyproject()

    assert "version" not in pyproject["project"]
    assert pyproject["tool"]["setuptools"]["dynamic"]["version"] == {
        "attr": "autonomedia.__version__"
    }


def test_changelog_headline_matches_package_version():
    headings = _CHANGELOG_RELEASE.findall((ROOT / "docs" / "CHANGELOG.md").read_text())

    assert headings[0] == autonomedia.__version__


async def test_health_payload_reports_the_package_version(monkeypatch):
    async def healthy() -> dict[str, str]:
        return {"database": "healthy", "browser": "healthy"}

    monkeypatch.setattr(health, "get_health_status", healthy)

    payload = await health.health_check()

    assert payload["version"] == autonomedia.__version__
