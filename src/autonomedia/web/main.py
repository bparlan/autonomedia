# src/autonomedia/web/main.py

import uvicorn

from autonomedia.core.config import load_settings
from autonomedia.core.logging import configure_logging

from .app import app

HOST = "0.0.0.0"
PORT = 8000


def main() -> None:
    load_settings()
    configure_logging()
    uvicorn.run(app, host=HOST, port=PORT)


if __name__ == "__main__":
    main()
