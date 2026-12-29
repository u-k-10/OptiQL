from fastapi import APIRouter, Request, status

from app.core.logging import get_logger
from app.models.benchmark import BenchmarkRequest, BenchmarkResponse
from app.services.benchmark_service import benchmark_service

logger = get_logger(__name__)

router = APIRouter()


@router.post(
    "/benchmark",
    response_model=BenchmarkResponse,
    status_code=status.HTTP_200_OK,
    summary="Compare Original vs Optimized SQL Execution Plans",
    description="Compares execution plan metrics (Total Cost, Seq Scans, Index Scans, Planned Rows) between original and optimized queries.",
    response_description="Quantitative comparison with cost reduction percentage and scan shifts.",
)
async def compare_query_benchmark(
    request: BenchmarkRequest, req: Request
) -> BenchmarkResponse:
    """Compare database execution plan metrics between original and optimized SQL."""
    client_host = req.client.host if req.client else "unknown"

    logger.info(
        "Received benchmark comparison request | client=%s | dialect=%s | mode=%s",
        client_host,
        request.dialect.value,
        request.mode,
    )

    return benchmark_service.compare_plans(request)
