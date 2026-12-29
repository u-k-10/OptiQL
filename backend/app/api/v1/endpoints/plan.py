from fastapi import APIRouter, Request, status

from app.core.logging import get_logger
from app.models.plan import PlanAnalysisRequest, PlanAnalysisResponse
from app.services.execution_plan_analyzer import execution_plan_analyzer_service

logger = get_logger(__name__)

router = APIRouter()


@router.post(
    "/plan/analyze",
    response_model=PlanAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Analyze Database Execution Plan",
    description="Parses and diagnoses PostgreSQL EXPLAIN / EXPLAIN ANALYZE execution plans to highlight bottlenecks, estimation errors, and disk spills.",
    response_description="Structured execution plan breakdown with bottlenecks and tuning advice.",
)
async def analyze_execution_plan(
    request: PlanAnalysisRequest, req: Request
) -> PlanAnalysisResponse:
    """Analyze database execution plan for cost and scan bottlenecks."""
    client_host = req.client.host if req.client else "unknown"

    logger.info(
        "Received execution plan analysis request | client=%s | dialect=%s",
        client_host,
        request.dialect.value,
    )

    return execution_plan_analyzer_service.analyze(request)
