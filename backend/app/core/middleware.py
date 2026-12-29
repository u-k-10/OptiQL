import time
import uuid
from collections import defaultdict
from typing import Callable, Dict, List
from fastapi import Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class RequestTracingAndSecurityMiddleware(BaseHTTPMiddleware):
    """Injects X-Request-ID, tracks response latency, adds security headers, and logs audit events."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        start_time = time.perf_counter()

        # Extract or generate Request ID
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id

        # Process request
        try:
            response = await call_next(request)
        except Exception as exc:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            logger.error(
                "Unhandled exception | req_id=%s | path=%s | duration_ms=%.2f | error=%s",
                request_id,
                request.url.path,
                duration_ms,
                exc,
            )
            raise

        duration_ms = (time.perf_counter() - start_time) * 1000.0

        # Inject tracing and security headers
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{duration_ms:.2f}ms"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # Log request metrics
        client_ip = request.client.host if request.client else "unknown"
        logger.info(
            "%s %s %d | req_id=%s | client=%s | latency=%.2fms",
            request.method,
            request.url.path,
            response.status_code,
            request_id,
            client_ip,
            duration_ms,
        )

        return response


class RateLimiterMiddleware(BaseHTTPMiddleware):
    """
    In-memory sliding window rate limiter per client IP with bounded memory and stale IP eviction.

    Note: In multi-worker or multi-instance clustered deployments, a shared Redis-backed
    rate limiter should be utilized instead.
    """

    MAX_TRACKED_CLIENTS = 10000
    CLEANUP_INTERVAL_SECONDS = 60.0

    # Exact health probe paths exempt from rate limiting (path-aware matching —
    # never a substring check, so e.g. /api/something/health/foo is NOT exempt).
    HEALTH_EXEMPT_PATHS = frozenset(
        {
            f"{settings.API_V1_STR}/health",
            "/health",
        }
    )

    def __init__(self, app, requests_per_minute: int = 120):
        super().__init__(app)
        self.limit = requests_per_minute
        self.requests: Dict[str, List[float]] = defaultdict(list)
        self._last_cleanup = time.time()

    @classmethod
    def is_health_exempt(cls, path: str) -> bool:
        """Exact, path-aware health exemption check (trailing slash tolerant)."""
        return path.rstrip("/") in cls.HEALTH_EXEMPT_PATHS

    def _evict_stale_clients(self, window_start: float) -> None:
        """Periodically remove inactive IPs to prevent unbounded memory growth."""
        stale_ips = [
            ip for ip, timestamps in self.requests.items()
            if not timestamps or timestamps[-1] < window_start
        ]
        for ip in stale_ips:
            self.requests.pop(ip, None)

        # If still exceeds max capacity, drop oldest entries
        if len(self.requests) > self.MAX_TRACKED_CLIENTS:
            excess = len(self.requests) - self.MAX_TRACKED_CLIENTS
            for ip in list(self.requests.keys())[:excess]:
                self.requests.pop(ip, None)

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Exempt internal health check probes from rate limiting (exact paths)
        if self.is_health_exempt(request.url.path):
            return await call_next(request)

        client_ip = request.client.host if request.client else "127.0.0.1"
        now = time.time()
        window_start = now - 60.0

        # Periodic eviction
        if now - self._last_cleanup > self.CLEANUP_INTERVAL_SECONDS:
            self._evict_stale_clients(window_start)
            self._last_cleanup = now

        # Purge timestamps older than 60 seconds for this client
        recent_requests = [ts for ts in self.requests[client_ip] if ts > window_start]
        self.requests[client_ip] = recent_requests

        if len(recent_requests) >= self.limit:
            logger.warning("Rate limit exceeded for client: %s", client_ip)
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": "Too many requests. Please slow down and retry in a minute.",
                        "details": {"limit_per_minute": self.limit},
                    }
                },
                headers={"Retry-After": "60"},
            )

        self.requests[client_ip].append(now)
        return await call_next(request)
