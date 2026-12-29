import os
import pytest
from fastapi.testclient import TestClient

# Ensure test environment
os.environ["ENVIRONMENT"] = "testing"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_sql_optimizer.db"

from app.main import app


@pytest.fixture(scope="session")
def client() -> TestClient:
    """Test client fixture for the FastAPI application."""
    with TestClient(app) as test_client:
        yield test_client
