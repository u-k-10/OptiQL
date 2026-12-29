import json
from typing import Annotated, Any, List, Optional, Union
from pydantic import AnyHttpUrl, BeforeValidator, computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def parse_cors_origins(v: Any) -> List[str]:
    """Parse CORS origins from JSON list string or comma-separated string."""
    if isinstance(v, str) and not v.startswith("["):
        return [i.strip() for i in v.split(",") if i.strip()]
    elif isinstance(v, str) and v.startswith("["):
        try:
            parsed = json.loads(v)
            if isinstance(parsed, list):
                return [str(item) for item in parsed]
        except json.JSONDecodeError:
            pass
    elif isinstance(v, list):
        return [str(item) for item in v]
    return []


class Settings(BaseSettings):
    """Application settings and environment configuration."""

    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    PROJECT_NAME: str = "AI SQL Optimizer"
    VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"

    # Server settings
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    LOG_LEVEL: str = "INFO"

    # API Prefix
    API_V1_STR: str = "/api/v1"

    # Validation & Limits
    MAX_QUERY_LENGTH: int = 50000
    MAX_SCHEMA_LENGTH: int = 100000

    # AI Provider Settings
    AI_PROVIDER: str = "gemini"
    AI_API_KEY: Optional[str] = None
    AI_MODEL: str = "gemini-2.5-flash"
    AI_TIMEOUT_SECONDS: float = 15.0

    # Application Database (auth, users, history, app persistence)
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/sql_optimizer.db"

    # Workload / Query Database (OPTIONAL)
    # Dedicated read-only PostgreSQL connection used EXCLUSIVELY for planner
    # evidence (EXPLAIN FORMAT JSON) against the user's actual workload schema.
    # This must NEVER point at the application database. When unset, the
    # optimizer runs in explicit HEURISTIC_FALLBACK mode.
    WORKLOAD_DATABASE_URL: Optional[str] = None

    # Security & JWT Authentication
    JWT_SECRET_KEY: str = "change-this-secret-key-in-production-ai-sql-optimizer-jwt"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours

    # Rate Limiting (Phase 13)
    RATE_LIMIT_PER_MINUTE: int = 120

    # CORS Origins
    BACKEND_CORS_ORIGINS: Annotated[
        List[str],
        BeforeValidator(parse_cors_origins),
    ] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
    ]

    @computed_field
    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @model_validator(mode="after")
    def validate_production_keys(self) -> "Settings":
        if self.is_production:
            if (
                self.JWT_SECRET_KEY
                == "change-this-secret-key-in-production-ai-sql-optimizer-jwt"
                or len(self.JWT_SECRET_KEY) < 32
            ):
                # FAIL FAST: an insecure JWT secret in production is a hard
                # error, not a warning. The service must refuse to start.
                raise ValueError(
                    "Insecure or default JWT_SECRET_KEY detected in production environment. "
                    "Configure a cryptographically strong 32+ character secret via the "
                    "JWT_SECRET_KEY environment variable before starting the service."
                )
        return self


settings = Settings()

