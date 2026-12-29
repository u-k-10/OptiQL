from fastapi import APIRouter
from app.api.v1.endpoints import (
    auth,
    benchmark,
    format,
    health,
    history,
    optimize,
    plan,
    rewrite,
)

api_router = APIRouter()

# Register endpoint routers
api_router.include_router(health.router, tags=["Health"])
api_router.include_router(auth.router, tags=["Authentication"])
api_router.include_router(format.router, tags=["Formatter"])
api_router.include_router(rewrite.router, tags=["Rewrite Engine"])
api_router.include_router(optimize.router, tags=["Optimizer"])
api_router.include_router(history.router, tags=["History"])
api_router.include_router(plan.router, tags=["Execution Plan"])
api_router.include_router(benchmark.router, tags=["Benchmark"])
