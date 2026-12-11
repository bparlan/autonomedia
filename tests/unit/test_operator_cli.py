"""Operator surface contract tests (INC-14).

Covers the settings-backed configuration API, the CLI login flow, the
packaging entry points, and the operator-facing justfile/.env.example
contracts. Every test is hermetic: no browser, no network, no real database
and no reliance on the developer's shell environment or ``.env``.
"""

import asyncio
import importlib
import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

settings_module = importlib.import_module("autonomedia.core.config.settings")
cli_main = importlib.import_module("autonomedia.cli.main")

# Every environment variable the settings contract is allowed to read. The
# fixture below removes them so a developer's .env/shell cannot leak in.
_SETTINGS_ENV_VARS = (
    "AUTONOMEDIA_DB_PATH",
    "BROWSER_DATA_DIR",
    "MASTODON_BROWSER_DATA_DIR",
    "LINKEDIN_BROWSER_DATA_DIR",
    "X_BROWSER_DATA_DIR",
    "MASTODON_URL",
    "LINKEDIN_URL",
    "X_URL",
    "MASTODON_AUTH_TOKEN",
    "LINKEDIN_AUTH_TOKEN",
    "X_AUTH_TOKEN",
)

_PLATFORMS = ("mastodon", "linkedin", "x")

_PLATFORM_TOKEN_VARS = {
    "mastodon": "MASTODON_AUTH_TOKEN",
    "linkedin": "LINKEDIN_AUTH_TOKEN",
    "x": "X_AUTH_TOKEN",
}

_PLATFORM_DIR_VARS = {
    "mastodon": "MASTODON_BROWSER_DATA_DIR",
    "linkedin": "LINKEDIN_BROWSER_DATA_DIR",
    "x": "X_BROWSER_DATA_DIR",
}


@pytest.fixture
def clean_settings_env(monkeypatch):
    """Remove every settings variable so defaults are observable."""
    for name in _SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------------------
# Settings: documented defaults, env precedence, per-platform resolution
# ---------------------------------------------------------------------------


def test_platform_registry_is_the_supported_three():
    assert settings_module.PLATFORMS == _PLATFORMS


def test_db_path_defaults_to_runtime_database(clean_settings_env):
    assert settings_module.Settings().db_path == Path("runtime/autonomedia.db")


def test_db_path_honors_autonomedia_db_path(clean_settings_env, monkeypatch, tmp_path):
    target = tmp_path / "custom.db"
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(target))

    assert settings_module.Settings().db_path == target


def test_browser_data_dir_defaults_to_runtime_profiles(clean_settings_env):
    assert settings_module.Settings().browser_data_dir == Path(
        "runtime/browser_profiles"
    )


def test_browser_data_dir_honors_browser_data_dir(
    clean_settings_env, monkeypatch, tmp_path
):
    target = tmp_path / "profiles"

    monkeypatch.setenv("BROWSER_DATA_DIR", str(target))

    assert settings_module.Settings().browser_data_dir == target


@pytest.mark.parametrize("platform", _PLATFORMS)
def test_profile_dir_defaults_to_platform_subdirectory(
    platform, clean_settings_env
):
    expected = Path("runtime/browser_profiles") / platform

    assert settings_module.Settings().profile_dir(platform) == expected


@pytest.mark.parametrize("platform", _PLATFORMS)
def test_profile_dir_nests_under_browser_data_root(
    platform, clean_settings_env, monkeypatch, tmp_path
):
    root = tmp_path / "profiles"
    monkeypatch.setenv("BROWSER_DATA_DIR", str(root))

    assert settings_module.Settings().profile_dir(platform) == root / platform


@pytest.mark.parametrize("platform", _PLATFORMS)
def test_profile_dir_platform_override_beats_browser_data_root(
    platform, clean_settings_env, monkeypatch, tmp_path
):
    monkeypatch.setenv("BROWSER_DATA_DIR", str(tmp_path / "root"))
    monkeypatch.setenv(_PLATFORM_DIR_VARS[platform], str(tmp_path / "own"))

    assert settings_module.Settings().profile_dir(platform) == tmp_path / "own"


@pytest.mark.parametrize(
    ("platform", "url"),
    [
        ("mastodon", "https://mastodon.social"),
        ("linkedin", "https://www.linkedin.com"),
        ("x", "https://x.com"),
    ],
)
def test_platform_url_maps_each_platform(platform, url, clean_settings_env):
    assert settings_module.Settings().platform_url(platform) == url


@pytest.mark.parametrize("platform", _PLATFORMS)
def test_auth_token_reads_the_platform_specific_variable(
    platform, clean_settings_env, monkeypatch
):
    env_var = _PLATFORM_TOKEN_VARS[platform]
    assert settings_module.Settings().auth_token(platform) is None

    monkeypatch.setenv(env_var, "secret-token")

    assert settings_module.Settings().auth_token(platform) == "secret-token"


def test_load_settings_reads_dotenv_once_per_process(monkeypatch):
    calls = []

    def fake_load_dotenv(*args, **kwargs):
        calls.append((args, kwargs))

    monkeypatch.setattr(settings_module, "load_dotenv", fake_load_dotenv)
    monkeypatch.setattr(settings_module, "_loaded", False, raising=False)

    first = settings_module.load_settings()
    second = settings_module.load_settings()

    assert isinstance(first, settings_module.Settings)
    assert isinstance(second, settings_module.Settings)
    assert len(calls) == 1


# ---------------------------------------------------------------------------
# CLI: parser, dispatch, and the browser login flow
# ---------------------------------------------------------------------------


def test_login_parser_accepts_known_platform():
    args = cli_main.parse_args(["login", "x"])

    assert (args.command, args.platform) == ("login", "x")


@pytest.mark.parametrize("platform", ["myspace", "mastodon.social"])
def test_login_parser_rejects_unknown_platform(platform):
    with pytest.raises(SystemExit) as excinfo:
        cli_main.parse_args(["login", platform])

    assert excinfo.value.code == 2


def test_main_exits_with_usage_error_for_unknown_login_platform(monkeypatch):
    monkeypatch.setattr(cli_main, "load_settings", lambda: settings_module.settings)
    monkeypatch.setattr(cli_main, "configure_logging", lambda *args, **kwargs: None)

    with pytest.raises(SystemExit) as excinfo:
        cli_main.main(["login", "myspace"])

    assert excinfo.value.code == 2


def test_main_dispatches_login_to_async_login_platform(monkeypatch):
    dispatched = []

    async def fake_login_platform(platform):
        dispatched.append(platform)
        return Path("unused")

    monkeypatch.setattr(cli_main, "login_platform", fake_login_platform)
    monkeypatch.setattr(cli_main, "load_settings", lambda: settings_module.settings)
    monkeypatch.setattr(cli_main, "configure_logging", lambda *args, **kwargs: None)

    cli_main.main(["login", "mastodon"])

    assert dispatched == ["mastodon"]


class _FakePage:
    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.goto_calls: list[str] = []

    async def goto(self, url: str) -> None:
        self.events.append("goto")
        self.goto_calls.append(url)


class _FakeProviderContext:
    def __init__(
        self, events: list[str], page: _FakePage, pages: list[_FakePage]
    ) -> None:
        self.events = events
        self.page = page
        self._pages = pages
        self.new_page_calls = 0

    @property
    def pages(self) -> list[_FakePage]:
        return self._pages

    async def new_page(self) -> _FakePage:
        self.new_page_calls += 1
        return self.page

    async def __aenter__(self) -> "_FakeProviderContext":
        self.events.append("enter")
        return self

    async def __aexit__(self, *exc_info) -> bool:
        self.events.append("exit")
        return False


@pytest.mark.parametrize("platform", _PLATFORMS)
@pytest.mark.parametrize(
    "has_existing_page", [True, False], ids=["existing-page", "new-page"]
)
async def test_login_platform_creates_profile_and_drives_browser(
    platform, has_existing_page, monkeypatch, tmp_path, clean_settings_env
):
    root = tmp_path / "profiles"
    monkeypatch.setenv("BROWSER_DATA_DIR", str(root))
    settings = settings_module.Settings()
    monkeypatch.setattr(cli_main, "settings", settings)

    events: list[str] = []
    page = _FakePage(events)
    context = _FakeProviderContext(
        events, page, [page] if has_existing_page else []
    )
    factory_calls: list[tuple[str, str]] = []

    def provider_factory(user_data_dir, *, task_id):
        # The profile must already exist before the browser provider opens it.
        assert Path(user_data_dir).is_dir()
        factory_calls.append((user_data_dir, task_id))
        return context

    waits: list[str] = []

    def wait(message):
        events.append("wait")
        waits.append(message)

    returned = await cli_main.login_platform(
        platform, provider_factory=provider_factory, wait=wait
    )

    profile_dir = root / platform
    assert returned == profile_dir
    assert profile_dir.is_dir()
    assert factory_calls == [(str(profile_dir), f"login-{platform}")]
    assert page.goto_calls == [settings.platform_url(platform)]
    assert context.new_page_calls == (0 if has_existing_page else 1)
    assert len(waits) == 1
    assert isinstance(waits[0], str) and waits[0]
    assert events.index("wait") < events.index("exit")


# ---------------------------------------------------------------------------
# Database path resolution
# ---------------------------------------------------------------------------


def test_db_path_prefers_autonomedia_db_path(clean_settings_env, monkeypatch, tmp_path):
    database = importlib.import_module("autonomedia.core.database")
    target = tmp_path / "override.db"
    monkeypatch.setenv("AUTONOMEDIA_DB_PATH", str(target))

    assert database._db_path() == str(target)


def test_db_path_falls_back_to_the_settings_default(clean_settings_env):
    database = importlib.import_module("autonomedia.core.database")

    assert database._db_path() == str(database.settings.db_path)


# ---------------------------------------------------------------------------
# Scheduler / manual runner consume settings, not raw env defaults
# ---------------------------------------------------------------------------


async def test_scheduler_builds_handler_profile_from_settings(
    monkeypatch, tmp_path, clean_settings_env
):
    scheduler = importlib.import_module("autonomedia.scheduler")
    root = tmp_path / "profiles"
    monkeypatch.setenv("BROWSER_DATA_DIR", str(root))
    monkeypatch.setenv("MASTODON_AUTH_TOKEN", "mastodon-token")
    settings = settings_module.Settings()
    monkeypatch.setattr(scheduler, "settings", settings, raising=False)

    captured = {}

    class FakeHandler:
        def __init__(self, browser_data_dir, *, task_id=None, auth_token=None):
            captured["browser_data_dir"] = browser_data_dir
            captured["task_id"] = task_id
            captured["auth_token"] = auth_token

        async def post(self, text, options=None):
            return {"url": "https://example.test/1"}

    monkeypatch.setattr(scheduler, "HANDLERS", {"mastodon": FakeHandler})
    monkeypatch.setattr(scheduler, "_is_platform_paused", lambda platform: False)
    monkeypatch.setattr(scheduler, "_get_last_posted_at", lambda idea_id, platform: None)

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(scheduler, "mark_posted", noop)
    monkeypatch.setattr(scheduler, "record_post", noop)
    monkeypatch.setattr(asyncio, "sleep", noop)

    idea = {
        "id": "idea-1",
        "platforms": ["mastodon"],
        "verification_status": json.dumps({"mastodon": {"verified": True}}),
        "cooldown_hours": 168,
        "base_content": "hello",
    }

    await scheduler.process_idea(idea)

    assert Path(captured["browser_data_dir"]) == settings.profile_dir("mastodon")
    assert captured["task_id"] == "idea-1"
    assert captured["auth_token"] == "mastodon-token"


async def test_run_manual_builds_handler_profile_from_settings(
    monkeypatch, tmp_path, clean_settings_env
):
    run_manual = importlib.import_module("autonomedia.run_manual")
    root = tmp_path / "profiles"
    monkeypatch.setenv("BROWSER_DATA_DIR", str(root))
    monkeypatch.setenv("LINKEDIN_AUTH_TOKEN", "linkedin-token")
    settings = settings_module.Settings()
    monkeypatch.setattr(run_manual, "settings", settings, raising=False)

    captured = {}

    class FakeHandler:
        def __init__(self, browser_data_dir, *, task_id=None, auth_token=None):
            captured["browser_data_dir"] = browser_data_dir
            captured["task_id"] = task_id
            captured["auth_token"] = auth_token

        async def post(self, text, options=None):
            captured["text"] = text
            return {"success": True, "url": "https://example.test/2"}

    for handler_name in ("LinkedInHandler", "MastodonHandler", "XHandler"):
        monkeypatch.setattr(run_manual, handler_name, FakeHandler)
    monkeypatch.setattr(
        run_manual,
        "rewrite_for_platform",
        lambda content, platform, link: f"rewritten:{platform}",
    )

    async def fake_get_idea(idea_id):
        return {"base_content": "base", "link_url": "https://ref.test"}

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(run_manual, "async_get_idea", fake_get_idea)
    monkeypatch.setattr(run_manual, "async_mark_posted", noop)
    monkeypatch.setattr(run_manual, "async_record_post", noop)
    monkeypatch.setattr(run_manual, "async_update_idea_status", noop)

    await run_manual.run_one_shot("idea-1", ["linkedin"])

    assert Path(captured["browser_data_dir"]) == settings.profile_dir("linkedin")
    assert captured["task_id"] == "idea-1"
    assert captured["auth_token"] == "linkedin-token"
    assert captured["text"] == "rewritten:linkedin"


# ---------------------------------------------------------------------------
# Packaging entry points
# ---------------------------------------------------------------------------

EXPECTED_CONSOLE_SCRIPTS = {
    "autonomedia-serve": ("autonomedia.web.main", "main"),
    "autonomedia-scheduler": ("autonomedia.scheduler", "main"),
    "autonomedia-ideas": ("autonomedia.cli.main", "main"),
}


def test_console_scripts_point_at_importable_callables():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    scripts = pyproject["project"]["scripts"]

    for script_name, (module_name, attribute) in EXPECTED_CONSOLE_SCRIPTS.items():
        assert scripts[script_name] == f"{module_name}:{attribute}"
        target = getattr(importlib.import_module(module_name), attribute)
        assert callable(target)


# ---------------------------------------------------------------------------
# Operator docs / justfile
# ---------------------------------------------------------------------------

_ENV_EXAMPLE_KEYS = {
    "AUTONOMEDIA_DB_PATH",
    "BROWSER_DATA_DIR",
    "MASTODON_URL",
    "MASTODON_AUTH_TOKEN",
    "LINKEDIN_URL",
    "LINKEDIN_AUTH_TOKEN",
    "X_URL",
    "X_AUTH_TOKEN",
    "GEMINI_API_KEY",
}

_SECRET_ENV_KEYS = {
    "MASTODON_AUTH_TOKEN",
    "LINKEDIN_AUTH_TOKEN",
    "X_AUTH_TOKEN",
    "GEMINI_API_KEY",
}


def _parse_dotenv_lines(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = stripped.partition("=")
        assert separator, f"malformed line in {path}: {line!r}"
        values[key.strip()] = value.strip().strip("'\"")
    return values


def test_env_example_lists_every_variable_and_keeps_secrets_empty():
    values = _parse_dotenv_lines(ROOT / ".env.example")

    missing = _ENV_EXAMPLE_KEYS - values.keys()
    assert not missing, f".env.example is missing: {sorted(missing)}"
    for key in _SECRET_ENV_KEYS:
        assert values[key] == "", f".env.example leaks a value for {key}"


JUST = shutil.which("just")


def _just_dry_run(recipe: str, *args: str) -> str:
    assert JUST, "the `just` CLI is required to verify recipe behavior"
    result = subprocess.run(
        [
            JUST,
            "--justfile",
            str(ROOT / "justfile"),
            "--working-directory",
            str(ROOT),
            "--dry-run",
            recipe,
            *args,
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout
    # `just --dry-run` echoes the rendered command on stderr.
    return result.stdout


_FORBIDDEN_JUST_LITERALS = (
    "Test Topic",
    "Test Content",
    "test-id",
    "--idea-id",
    "--platforms",
)


@pytest.mark.parametrize(
    ("recipe", "args", "expected_command"),
    [
        pytest.param(
            "create-idea",
            ("topic-sentinel", "content-sentinel", "mastodon"),
            r"run_manual\s+create\s+[\"']?topic-sentinel[\"']?\s+"
            r"[\"']?content-sentinel[\"']?\s+[\"']?mastodon[\"']?",
            id="create-idea-forwards-all-arguments",
        ),
        pytest.param(
            "create-idea",
            ("topic-sentinel", "content-sentinel"),
            r"run_manual\s+create\s+[\"']?topic-sentinel[\"']?\s+"
            r"[\"']?content-sentinel[\"']?\s+[\"']?mastodon[\"']?",
            id="create-idea-defaults-platform-to-mastodon",
        ),
        pytest.param(
            "approve",
            ("idea-sentinel", "linkedin"),
            r"run_manual\s+approve\s+[\"']?idea-sentinel[\"']?\s+"
            r"[\"']?linkedin[\"']?",
            id="approve-forwards-idea-and-platform",
        ),
        pytest.param(
            "post-one-shot",
            ("idea-sentinel", "mastodon linkedin"),
            r"run_manual\s+post\s+[\"']?idea-sentinel[\"']?\s+"
            r"[\"']?mastodon\s+linkedin[\"']?",
            id="post-one-shot-forwards-idea-and-platforms",
        ),
        pytest.param(
            "login",
            ("x",),
            r"(autonomedia(?:\.cli(?:\.main)?)?|autonomedia-ideas)\s+login\s+"
            r"[\"']?x[\"']?",
            id="login-forwards-platform",
        ),
    ],
)
def test_just_recipes_forward_arguments_without_hardcoded_values(
    recipe, args, expected_command
):
    output = _just_dry_run(recipe, *args)

    assert re.search(expected_command, output), output
    for literal in _FORBIDDEN_JUST_LITERALS:
        assert literal not in output, f"{recipe} still hardcodes {literal!r}"
