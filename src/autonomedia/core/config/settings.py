"""Environment-backed runtime settings.

``load_settings()`` is the single dotenv bootstrap: process entrypoints call it
once and everything else reads the ``settings`` singleton. Values are resolved
lazily, so tests can change the environment without re-importing.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_DB_PATH = Path("runtime/autonomedia.db")
DEFAULT_BROWSER_DATA_DIR = Path("runtime/browser_profiles")

PLATFORMS: tuple[str, ...] = ("mastodon", "linkedin", "x")

_DEFAULT_URLS = {
    "mastodon": "https://mastodon.social",
    "linkedin": "https://www.linkedin.com",
    "x": "https://x.com",
}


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

    def auth_token(self, platform: str) -> str | None:
        return os.getenv(f"{platform.upper()}_AUTH_TOKEN")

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

    @property
    def MASTODON_AUTH_TOKEN(self) -> str | None:
        return self.auth_token("mastodon")

    @property
    def LINKEDIN_AUTH_TOKEN(self) -> str | None:
        return self.auth_token("linkedin")

    @property
    def X_AUTH_TOKEN(self) -> str | None:
        return self.auth_token("x")


settings = Settings()

_loaded = False


def load_settings() -> Settings:
    """Load ``.env`` once per process and return the settings singleton."""
    global _loaded
    if not _loaded:
        load_dotenv()
        _loaded = True
    return settings
