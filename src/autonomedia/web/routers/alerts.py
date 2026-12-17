"""``GET /api/alerts``: the alert rules that hold right now, and the registry."""

from typing import Any

from fastapi import APIRouter

from autonomedia import alerts

router = APIRouter()


@router.get("/alerts")
def get_alerts() -> dict[str, Any]:
    """Local state only; a plain ``def`` so it runs off the event loop."""
    return {"alerts": alerts.active(), "rules": alerts.rules()}
