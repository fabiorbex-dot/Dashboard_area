"""Security headers, rate limit, and request logging without secret leakage."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.core.logging_utils import get_logger
from app.core.rate_limit import limiter

log = get_logger("dac.access")

# Paths where request bodies must never be logged
_NO_BODY_LOG_PREFIXES = ("/api/v1/auth/login", "/api/v1/auth/refresh")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy",
            "geolocation=(), microphone=(), camera=()",
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        if get_settings().environment == "production":
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=63072000; includeSubDomains",
            )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.method == "OPTIONS":
            return await call_next(request)
        path = request.url.path
        if path.endswith(("/health", "/ready", "/metrics")):
            return await call_next(request)
        settings = get_settings()
        client = request.client.host if request.client else "unknown"
        key = f"ip:{client}"
        if not limiter.allow(key, limit=settings.rate_limit_per_minute, window_seconds=60.0):
            from app.core.metrics import incr

            incr("rate_limited_total")
            log.warning("rate_limited", extra={"path": path})
            return JSONResponse(
                status_code=429,
                content={"detail": "rate limit exceeded"},
                headers={"Retry-After": "60"},
            )
        return await call_next(request)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            path = request.url.path
            # Never attach Authorization or query secrets
            extra = {
                "request_id": request_id,
                "method": request.method,
                "path": path,
                "status": status_code,
                "duration_ms": duration_ms,
            }
            if any(path.startswith(p) for p in _NO_BODY_LOG_PREFIXES):
                log.info("auth_endpoint", extra=extra)
            else:
                log.info("request", extra=extra)
