"""Environment-backed runtime settings.

``load_settings()`` is the single dotenv bootstrap: process entrypoints call it
once and everything else reads the ``settings`` singleton. Values are resolved
lazily, so tests can change the environment without re-importing.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

from .platforms import PLATFORM_META

DEFAULT_DB_PATH = Path("runtime/autonomedia.db")
DEFAULT_BROWSER_DATA_DIR = Path("runtime/browser_profiles")

_DEFAULT_URLS = {name: spec.login_url for name, spec in PLATFORM_META.items()}


class Settings:
    """Resolved configuration for one process environment."""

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
    def publish_min_interval_seconds(self) -> float:
        return float(os.getenv("PUBLISH_MIN_INTERVAL_SECONDS", "30"))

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
