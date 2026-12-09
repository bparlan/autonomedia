# src/autonomedia/web/app.py

from fastapi import FastAPI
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
@app.get("/")
async def read_root():
    return {"message": "Welcome to Autonomedia API"}

