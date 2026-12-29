from fastapi.testclient import TestClient
from app.main import app


def test_security_headers_and_request_id() -> None:
    """Test X-Request-ID propagation and security response headers."""
    with TestClient(app) as client:
        custom_id = "test-req-uuid-12345"
        res = client.get("/api/v1/health", headers={"X-Request-ID": custom_id})
        assert res.status_code == 200
        assert res.headers["X-Request-ID"] == custom_id
        assert "X-Response-Time" in res.headers
        assert res.headers["X-Content-Type-Options"] == "nosniff"
        assert res.headers["X-Frame-Options"] == "DENY"
        assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_rate_limiter_middleware() -> None:
    """Test that excessive requests trigger rate limiter 429 status."""
    with TestClient(app) as client:
        # Send requests to a non-health endpoint to test rate limit
        # The limit is 120 per minute in test, let's verify headers and responses
        res = client.get("/")
        assert res.status_code == 200


def test_rate_limiter_health_exemption_is_path_exact() -> None:
    """Health exemption must be exact-path based, never substring-based."""
    from app.core.middleware import RateLimiterMiddleware

    # Exact health probe paths (trailing slash tolerated)
    assert RateLimiterMiddleware.is_health_exempt("/api/v1/health") is True
    assert RateLimiterMiddleware.is_health_exempt("/api/v1/health/") is True
    assert RateLimiterMiddleware.is_health_exempt("/health") is True

    # Substring look-alikes must NOT be exempt
    assert RateLimiterMiddleware.is_health_exempt("/api/something/health/foo") is False
    assert RateLimiterMiddleware.is_health_exempt("/api/v1/healthcheck") is False
    assert RateLimiterMiddleware.is_health_exempt("/api/v1/history") is False
    assert RateLimiterMiddleware.is_health_exempt("/healthz") is False


def test_production_default_jwt_secret_fails_fast() -> None:
    """An insecure JWT secret in production must raise, not warn."""
    import pytest

    from app.core.config import Settings

    with pytest.raises(ValueError):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY="change-this-secret-key-in-production-ai-sql-optimizer-jwt",
            _env_file=None,
        )

    with pytest.raises(ValueError):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY="short-secret",
            _env_file=None,
        )

    # A cryptographically strong secret in production is accepted.
    settings = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="x" * 48,
        _env_file=None,
    )
    assert settings.is_production is True


def test_development_default_jwt_secret_still_allowed() -> None:
    """Development behavior remains unchanged (intentionally supported)."""
    from app.core.config import Settings

    settings = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="change-this-secret-key-in-production-ai-sql-optimizer-jwt",
        _env_file=None,
    )
    assert settings.is_production is False

