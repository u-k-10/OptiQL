from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator, Dict
from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.api import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import get_logger, setup_logging
from app.core.middleware import RateLimiterMiddleware, RequestTracingAndSecurityMiddleware
from app.db.session import init_db

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Lifespan context manager for startup and shutdown events."""
    setup_logging()
    logger.info("Starting up %s v%s in %s mode...", settings.PROJECT_NAME, settings.VERSION, settings.ENVIRONMENT)
    logger.info("Configured CORS origins: %s", settings.BACKEND_CORS_ORIGINS)

    # Initialize database tables
    await init_db()

    yield
    logger.info("Shutting down %s...", settings.PROJECT_NAME)


def create_application() -> FastAPI:
    """Factory function to configure and instantiate the FastAPI application."""
    application = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        description="AI-powered SQL analysis and optimization platform backend.",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url=f"{settings.API_V1_STR}/openapi.json",
        lifespan=lifespan,
    )

    # 1. CORS Middleware
    if settings.BACKEND_CORS_ORIGINS:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=[str(origin) for origin in settings.BACKEND_CORS_ORIGINS],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # 2. Production Security & Tracing Middleware (Phase 13)
    application.add_middleware(RequestTracingAndSecurityMiddleware)

    # 3. Rate Limiting Middleware (Phase 13)
    application.add_middleware(
        RateLimiterMiddleware, requests_per_minute=settings.RATE_LIMIT_PER_MINUTE
    )

    # 4. Standardized Error Handlers
    register_exception_handlers(application)

    # 5. Mount API Routers
    application.include_router(api_router, prefix=settings.API_V1_STR)

    # 6. Mount Static Frontend Assets (Production SPA)
    import os
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import FileResponse

    if os.path.isdir("static"):
        if os.path.isdir("static/assets"):
            application.mount("/assets", StaticFiles(directory="static/assets"), name="assets")

        @application.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> Any:
            # Do not intercept API or documentation paths
            if full_path.startswith("api/") or full_path in ("docs", "redoc", "openapi.json"):
                return None
            file_path = os.path.join("static", full_path)
            if full_path and os.path.isfile(file_path):
                return FileResponse(file_path)
            index_path = os.path.join("static", "index.html")
            if os.path.isfile(index_path):
                return FileResponse(index_path)
            return {
                "name": settings.PROJECT_NAME,
                "version": settings.VERSION,
                "environment": settings.ENVIRONMENT,
                "docs": "/docs",
                "health": f"{settings.API_V1_STR}/health",
            }
    else:
        @application.get(
            "/",
            status_code=status.HTTP_200_OK,
            summary="Root API Info",
            tags=["Root"],
        )
        async def root_info() -> Dict[str, Any]:
            """Root entrypoint returning basic service information."""
            return {
                "name": settings.PROJECT_NAME,
                "version": settings.VERSION,
                "environment": settings.ENVIRONMENT,
                "docs": "/docs",
                "health": f"{settings.API_V1_STR}/health",
            }

    return application


app = create_application()
