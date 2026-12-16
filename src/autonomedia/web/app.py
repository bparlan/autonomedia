# src/autonomedia/web/app.py

from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from autonomedia import __version__

from .guard import RequestGuard
from .routers import (
    brands,
    compose,
    connections,
    contents,
    health,
    ideas,
    preview,
    publish,
    schedule,
    settings,
)

app = FastAPI(
    title="Autonomedia API",
    description="Main API for Autonomedia services",
    version=__version__,
)


@app.middleware("http")
async def no_cache_dashboard(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Keep the local rail's HTML and JS fresh after each edit."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# Added last, so it runs first: refuse foreign hosts and cross-site writes
# before any other middleware or route sees the request.
app.add_middleware(RequestGuard)

app.include_router(health.router, prefix="/api")
app.include_router(ideas.router, prefix="/api")
app.include_router(preview.router, prefix="/api")
app.include_router(connections.router, prefix="/api")
app.include_router(contents.router, prefix="/api")
app.include_router(brands.router, prefix="/api")
app.include_router(compose.router, prefix="/api")
app.include_router(publish.router, prefix="/api")
app.include_router(schedule.router, prefix="/api")
app.include_router(settings.router, prefix="/api")
app.mount("/static", StaticFiles(directory="frontend/static"), name="static")


@app.get("/", response_class=HTMLResponse)
def read_root() -> HTMLResponse:
    index = Path("frontend/public/index.html")
    return HTMLResponse(index.read_text(encoding="utf-8"))
