# src/autonomedia/web/main.py

import uvicorn

from src.autonomedia.core.logging import configure_logging

from .app import app

if __name__ == "__main__":
    configure_logging()
    uvicorn.run(app, host="0.0.0.0", port=8000)
