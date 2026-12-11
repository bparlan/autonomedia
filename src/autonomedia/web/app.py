# src/autonomedia/web/app.py

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from .routers import health, ideas, posting

app = FastAPI(
    title="Autonomedia API",
    description="Main API for Autonomedia services",
    version="0.1.0",
)

app.include_router(health.router, prefix="/api")
app.include_router(ideas.router, prefix="/api")
app.include_router(posting.router, prefix="/api")
app.mount("/static", StaticFiles(directory="frontend/static"), name="static")


@app.get("/", response_class=HTMLResponse)
def read_root() -> HTMLResponse:
    index = Path("frontend/public/index.html")
    return HTMLResponse(index.read_text(encoding="utf-8"))
