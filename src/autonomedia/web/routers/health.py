# src/autonomedia/web/routers/health.py

from fastapi import APIRouter, HTTPException

from src.autonomedia.checks.healthcheck import get_health_status
from src.autonomedia.core.status import HEALTHY, UNHEALTHY

router = APIRouter()


@router.get("/health")
async def health_check() -> dict[str, str]:
    try:
        status_data = await get_health_status()
        all_healthy = all(
            v == HEALTHY for v in status_data.values() if v in [HEALTHY, UNHEALTHY]
        )

        if all_healthy:
            return status_data
        else:
            # Filter out non-critical unhealthiness if any (e.g., tests skipped)
            unhealthy_components = {
                k: v for k, v in status_data.items() if v == UNHEALTHY
            }
            if unhealthy_components:
                raise HTTPException(status_code=503, detail=unhealthy_components)
            else:
                return status_data  # All critical components are healthy

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
