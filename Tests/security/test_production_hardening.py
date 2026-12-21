"""Production Settings fail-closed rules."""

from __future__ import annotations

import os

import pytest
from pydantic import ValidationError

os.environ.setdefault("SECRET_KEY", "test-secret-key-32-characters-min!")

from app.core.config import Settings


def _prod_kwargs(**overrides):
    base = {
        "environment": "production",
        "debug": False,
        "secret_key": "production-grade-secret-key-32chars!!",
        "database_url": "postgresql+asyncpg://dac_api:Str0ngPass!@db.internal:5432/dac",
        "redis_url": "redis://redis.internal:6379/0",
        "queue_backend": "redis",
        "seed_bootstrap_admin": False,
        "cors_origins": ["https://dashboard.example.gov.it"],
        "log_level": "INFO",
    }
    base.update(overrides)
    return base


def test_production_settings_ok() -> None:
    s = Settings(**_prod_kwargs())
    assert s.environment == "production"
    assert s.queue_backend == "redis"
    assert s.seed_bootstrap_admin is False


@pytest.mark.parametrize(
    "overrides",
    [
        {"seed_bootstrap_admin": True},
        {"queue_backend": "memory"},
        {"cors_origins": ["http://localhost:5173"]},
        {"cors_origins": ["https://app.example.com", "http://127.0.0.1:3000"]},
        {"debug": True},
        {"log_level": "DEBUG"},
        {"database_url": "postgresql+asyncpg://dac_api:change-me@db.internal:5432/dac"},
        {"secret_key": "local-dev-secret-key-32-characters!"},
    ],
)
def test_production_rejects_unsafe(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        Settings(**_prod_kwargs(**overrides))
