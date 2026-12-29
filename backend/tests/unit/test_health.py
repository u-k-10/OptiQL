from fastapi import status
from fastapi.testclient import TestClient


def test_health_check_endpoint(client: TestClient) -> None:
    """Test the /api/v1/health endpoint returns healthy status and metadata."""
    response = client.get("/api/v1/health")
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["status"] == "healthy"
    assert "version" in data
    assert "environment" in data
    assert "timestamp" in data


def test_root_endpoint(client: TestClient) -> None:
    """Test the root / endpoint returns application info."""
    response = client.get("/")
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert "name" in data
    assert "version" in data
    assert data["health"] == "/api/v1/health"
    assert data["docs"] == "/docs"


def test_cors_headers(client: TestClient) -> None:
    """Test CORS headers on preflight OPTIONS request."""
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_not_found_structured_error(client: TestClient) -> None:
    """Test non-existent route returns standardized structured JSON error."""
    response = client.get("/api/v1/unknown-endpoint")
    assert response.status_code == status.HTTP_404_NOT_FOUND

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "HTTP_ERROR"
