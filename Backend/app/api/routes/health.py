"""Liveness / readiness / metrics — no secrets exposed."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app import __version__
from app.core.config import get_settings
from app.core.metrics import snapshot
from app.core.secrets import reveal
from db.session import get_engine

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "version": __version__,
        "environment": settings.environment,
    }


@router.get("/ready")
async def ready(response: Response) -> dict[str, Any]:
    """Readiness: DB required; Redis required when queue_backend=redis."""
    settings = get_settings()
    checks: dict[str, str] = {}
    ok = True

    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "fail"
        ok = False

    if settings.queue_backend == "redis":
        try:
            from redis.asyncio import Redis

            client = Redis.from_url(reveal(settings.redis_url), decode_responses=True)
            try:
                pong = await client.ping()
                checks["redis"] = "ok" if pong else "fail"
                if not pong:
                    ok = False
            finally:
                await client.aclose()
        except Exception:
            checks["redis"] = "fail"
            ok = False
    else:
        checks["redis"] = "skipped"

    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not_ready", "checks": checks}
    return {"status": "ready", "checks": checks}


@router.get("/metrics")
async def metrics() -> dict[str, Any]:
    """Basic process counters (ops triage; not full Prometheus)."""
    settings = get_settings()
    return {
        "version": __version__,
        "environment": settings.environment,
        "queue_backend": settings.queue_backend,
        "counters": snapshot(),
    }
