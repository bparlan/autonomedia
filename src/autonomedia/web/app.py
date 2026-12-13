# src/autonomedia/web/app.py

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from autonomedia import __version__

from .routers import (
    compose,
    connections,
    contents,
    health,
    ideas,
    preview,
    publish,
    schedule,
)

app = FastAPI(
    title="Autonomedia API",
    description="Main API for Autonomedia services",
    version=__version__,
)

app.include_router(health.router, prefix="/api")
app.include_router(ideas.router, prefix="/api")
app.include_router(preview.router, prefix="/api")
app.include_router(connections.router, prefix="/api")
app.include_router(contents.router, prefix="/api")
app.include_router(compose.router, prefix="/api")
app.include_router(publish.router, prefix="/api")
app.include_router(schedule.router, prefix="/api")
app.mount("/static", StaticFiles(directory="frontend/static"), name="static")


@app.get("/", response_class=HTMLResponse)
def read_root() -> HTMLResponse:
    index = Path("frontend/public/index.html")
    return HTMLResponse(index.read_text(encoding="utf-8"))
