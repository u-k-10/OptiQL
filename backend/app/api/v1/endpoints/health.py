from fastapi import APIRouter, status
from app.core.config import settings
from app.db.session import check_db_health
from app.models.health import HealthResponse

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Health Check",
    description="Returns the health status, environment, version, and database readiness of the API service.",
)
async def health_check() -> HealthResponse:
    """Return service health status and database readiness."""
    db_ok = await check_db_health()
    db_status = "connected" if db_ok else "disconnected"

    return HealthResponse(
        status="healthy" if db_ok else "degraded",
        environment=settings.ENVIRONMENT,
        version=settings.VERSION,
        database=db_status,
    )
