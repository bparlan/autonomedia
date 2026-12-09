# src/autonomedia/web/app.py

from fastapi import FastAPI

from .routers import health

app = FastAPI(
    title="Autonomedia API",
    description="Main API for Autonomedia services",
    version="0.1.0",
)

app.include_router(health.router, prefix="/api")

@app.get("/")
async def read_root():
    return {"message": "Welcome to Autonomedia API"}

