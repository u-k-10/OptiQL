from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Health check response payload."""

    status: str = Field(default="healthy", description="Current service health status")
    environment: str = Field(..., description="Running environment (e.g. development, production)")
    version: str = Field(..., description="Application version")
    database: Optional[str] = Field(default=None, description="Database connection status")
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="UTC timestamp of the health check",
    )
