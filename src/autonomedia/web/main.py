# src/autonomedia/web/main.py

import ipaddress
import logging

import uvicorn

from autonomedia.core.config import load_settings, settings
from autonomedia.core.logging import configure_logging

from .app import app

logger = logging.getLogger("autonomedia.web")


def bind_address() -> tuple[str, int]:
    """``AUTONOMEDIA_HOST``/``AUTONOMEDIA_PORT``; ``127.0.0.1:8000`` by default."""
    return settings.host, settings.port


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main() -> None:
    load_settings()
    configure_logging()
    host, port = bind_address()
    if not _is_loopback(host):
        logger.warning(
            "binding beyond loopback; the API has no login",
            extra={"host": host, "allowed_hosts": sorted(settings.allowed_hosts)},
        )
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
