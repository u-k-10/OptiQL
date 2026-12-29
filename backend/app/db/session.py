from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.logging import get_logger
from app.db.base import Base
import app.db.models  # noqa: F401 Ensure models are registered with Base

logger = get_logger(__name__)

from sqlalchemy.pool import NullPool

# For SQLite dev databases, ensure the parent directory exists so that the
# engine can create/open the database file regardless of working directory.
if settings.DATABASE_URL.startswith("sqlite"):
    import os
    from pathlib import Path

    db_file = settings.DATABASE_URL.split(":///", 1)[-1]
    if db_file and db_file != ":memory:":
        parent = Path(db_file).resolve().parent
        os.makedirs(parent, exist_ok=True)

# Configure async engine with appropriate pool / connect args
connect_args = {}
engine_kwargs = {"echo": False, "future": True}

if settings.DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False
elif settings.ENVIRONMENT == "testing" or "neon.tech" in settings.DATABASE_URL:
    engine_kwargs["poolclass"] = NullPool

engine = create_async_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    **engine_kwargs,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def init_db() -> None:
    """Initialize database tables on application startup if they do not already exist."""
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables verified and initialized successfully.")
    except Exception as exc:
        logger.error("Failed to initialize database tables: %s", exc)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an isolated async database session per request."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def check_db_health() -> bool:
    """Check whether database connection is alive and healthy."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.warning("Database health check probe failed: %s", exc)
        return False


# ---------------------------------------------------------------------------
# WORKLOAD / QUERY DATABASE (planner evidence source)
# ---------------------------------------------------------------------------
# This engine is strictly separate from the application engine above.
#
# APPLICATION DB  -> auth, users, history, application persistence.
# WORKLOAD DB     -> EXPLAIN (FORMAT JSON) planner evidence against the user's
#                    actual workload schema (PostgreSQL only).
#
# The optimizer must never receive an application session as a workload
# session. When WORKLOAD_DATABASE_URL is not configured, no workload engine
# exists and all evidence evaluation runs in explicit HEURISTIC_FALLBACK mode.
workload_engine = None
if settings.WORKLOAD_DATABASE_URL:
    if not settings.WORKLOAD_DATABASE_URL.startswith(("postgresql", "postgres")):
        logger.warning(
            "WORKLOAD_DATABASE_URL must be a PostgreSQL connection; "
            "planner evidence disabled (falling back to heuristics)."
        )
    else:
        workload_engine = create_async_engine(
            settings.WORKLOAD_DATABASE_URL,
            echo=False,
            future=True,
            poolclass=NullPool,
        )
        # Never log the URL or any credential material.
        logger.info("Workload database engine configured (planner evidence enabled).")


@asynccontextmanager
async def workload_session_scope() -> AsyncGenerator[Optional[AsyncSession], None]:
    """
    Yield an isolated async session bound to the configured WORKLOAD database,
    or None when no workload database is configured. Always used as:

        async with workload_session_scope() as workload_session:
            ... optimizer evidence evaluation ...

    The session is read-only by convention: it is only ever used to run
    EXPLAIN statements against the workload schema.
    """
    if workload_engine is None:
        yield None
        return
    async with AsyncSession(bind=workload_engine, expire_on_commit=False) as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
