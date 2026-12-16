"""Environment-backed runtime settings.

``load_settings()`` is the single dotenv bootstrap: process entrypoints call it
once and everything else reads the ``settings`` singleton. Values are resolved
lazily, so tests can change the environment without re-importing.
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv

from .platforms import PLATFORM_META

DEFAULT_DB_PATH = Path("runtime/autonomedia.db")
DEFAULT_BROWSER_DATA_DIR = Path("runtime/browser_profiles")

_DEFAULT_URLS = {name: spec.login_url for name, spec in PLATFORM_META.items()}


LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class Settings:
    """Resolved configuration for one process environment."""

    @property
    def host(self) -> str:
        """Bind address; loopback so nothing off this machine reaches the API."""
        return os.getenv("AUTONOMEDIA_HOST", "127.0.0.1").strip() or "127.0.0.1"

    @property
    def port(self) -> int:
        return int(os.getenv("AUTONOMEDIA_PORT", "8000"))

    @property
    def allowed_hosts(self) -> set[str]:
        """Host header names served: loopback plus ``AUTONOMEDIA_ALLOWED_HOSTS``."""
        extra = os.getenv("AUTONOMEDIA_ALLOWED_HOSTS", "")
        return set(LOOPBACK_HOSTS) | {
            name.strip().lower() for name in extra.split(",") if name.strip()
        }

    @property
    def db_path(self) -> Path:
        return Path(os.getenv("AUTONOMEDIA_DB_PATH", str(DEFAULT_DB_PATH)))

    @property
    def browser_data_dir(self) -> Path:
        return Path(os.getenv("BROWSER_DATA_DIR", str(DEFAULT_BROWSER_DATA_DIR)))

    def platform_url(self, platform: str) -> str:
        if platform not in _DEFAULT_URLS:
            raise ValueError(f"Unknown platform: {platform}")
        return os.getenv(f"{platform.upper()}_URL", _DEFAULT_URLS[platform])

    def profile_dir(self, platform: str) -> Path:
        override = os.getenv(f"{platform.upper()}_BROWSER_DATA_DIR")
        if override:
            return Path(override)
        return self.browser_data_dir / platform

    @property
    def publish_enabled(self) -> bool:
        """Kill switch for the only irreversible action; off by default."""
        return os.getenv("PUBLISH_ENABLED", "false").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }

    @property
    def brand_stale_days(self) -> int:
        """Days after which a manual brand handle check is considered stale."""
        try:
            return max(0, int(os.getenv("BRAND_STALE_DAYS", "90")))
        except ValueError:
            return 90

    @property
    def publish_min_interval_seconds(self) -> float:
        return float(os.getenv("PUBLISH_MIN_INTERVAL_SECONDS", "30"))

    @property
    def publishable_platforms(self) -> frozenset[str]:
        """Platforms whose live publish handler is enabled.

        Defaults to Mastodon. Add a platform only after its composer and
        publish evidence passed one supervised real post.
        """
        raw = os.getenv("PUBLISH_PLATFORMS", "mastodon")
        return frozenset(
            part.strip().lower() for part in raw.split(",") if part.strip()
        )

    @property
    def scheduler_mode(self) -> str:
        """``off``, ``dry`` or ``live``; off means no scheduler loop acts."""
        mode = os.getenv("SCHEDULER_MODE", "off").strip().lower()
        return mode if mode in {"off", "dry", "live"} else "off"

    @property
    def sched_platform_caps(self) -> dict[str, int]:
        """Per-platform daily published cap; malformed JSON keeps defaults."""
        default = {
            "x": 3,
            "linkedin": 1,
            "mastodon": 4,
            "bluesky": 6,
            "threads": 3,
            "facebook_pages": 2,
        }
        raw = os.getenv("SCHED_PLATFORM_CAPS")
        if not raw:
            return default
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return default
        merged = dict(default)
        merged.update(
            {
                str(key): int(value)
                for key, value in parsed.items()
                if isinstance(value, int | float)
            }
        )
        return merged

    @property
    def sched_min_gap_minutes(self) -> float:
        return float(os.getenv("SCHED_MIN_GAP_MINUTES", "90"))

    @property
    def sched_global_gap_minutes(self) -> float:
        return float(os.getenv("SCHED_GLOBAL_GAP_MINUTES", "15"))

    @property
    def sched_link_window_hours(self) -> float:
        return float(os.getenv("SCHED_LINK_WINDOW_HOURS", "72"))

    @property
    def sched_link_window_scope(self) -> str:
        """Which publishes claim a link: global (default), idea, or platform."""
        raw = os.getenv("SCHED_LINK_WINDOW_SCOPE", "global").strip().lower()
        return raw if raw in {"global", "idea", "platform"} else "global"

    @property
    def sched_soft_pool(self) -> int:
        return max(1, int(os.getenv("SCHED_SOFT_POOL", "10")))

    @property
    def sched_max_interval_days(self) -> float:
        return float(os.getenv("SCHED_MAX_INTERVAL_DAYS", "112"))

    @property
    def sched_tick_seconds(self) -> float:
        return max(1.0, float(os.getenv("SCHED_TICK_SECONDS", "60")))

    @property
    def llm_enabled(self) -> bool:
        """Kill switch for the model rewrite; ``off`` renders the idea verbatim."""
        return os.getenv("AUTONOMEDIA_LLM", "on").strip().lower() not in {
            "0",
            "false",
            "no",
            "off",
        }

    @property
    def freellmapi_base_url(self) -> str:
        """OpenAI-compatible gateway; local by default, never a remote host."""
        return (
            os.getenv("FREELLMAPI_BASE_URL")
            or os.getenv("OPENAI_BASE_URL")
            or "http://localhost:3001/v1"
        )

    @property
    def freellmapi_api_key(self) -> str:
        return os.getenv("FREELLMAPI_API_KEY") or os.getenv("OPENAI_API_KEY") or ""

    @property
    def freellmapi_model(self) -> str:
        return os.getenv("FREELLMAPI_MODEL", "auto")

    @property
    def freellmapi_reasoning_effort(self) -> str:
        return os.getenv("FREELLMAPI_REASONING_EFFORT", "low")


    # Legacy uppercase names kept for platform handlers written against them.
    @property
    def BASE_BROWSER_DATA_DIR(self) -> str:
        return str(self.browser_data_dir)

    @property
    def MASTODON_URL(self) -> str:
        return self.platform_url("mastodon")

    @property
    def LINKEDIN_URL(self) -> str:
        return self.platform_url("linkedin")

    @property
    def X_URL(self) -> str:
        return self.platform_url("x")


settings = Settings()

_loaded = False


def load_settings() -> Settings:
    """Load ``.env`` once per process and return the settings singleton."""
    global _loaded
    if not _loaded:
        load_dotenv()
        _loaded = True
    return settings
