"""FastAPI application entrypoint."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging_utils import configure_logging, get_logger
from app.core.middleware import (
    RateLimitMiddleware,
    RequestLoggingMiddleware,
    SecurityHeadersMiddleware,
)
from app.services import users as user_service
from db.session import get_session_factory


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    log = get_logger("dac.boot")
    log.info("application_start env=%s", settings.environment)
    log.info("settings_public %s", settings.safe_public_dict())

    if settings.seed_bootstrap_admin:
        password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD")
        email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "admin@example.local")
        if password:
            factory = get_session_factory()
            async with factory() as session:
                user = await user_service.ensure_bootstrap_admin(
                    session,
                    email=email,
                    password=password,
                )
                log.info("bootstrap_admin_ready user_id=%s", str(user.id))
            del password
        else:
            log.warning("bootstrap_skipped BOOTSTRAP_ADMIN_PASSWORD unset")

    yield
    get_logger("dac.boot").info("application_stop")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if settings.environment == "production" else "/docs",
        redoc_url=None if settings.environment == "production" else "/redoc",
        openapi_url=None if settings.environment == "production" else "/openapi.json",
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        max_age=600,
    )
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
