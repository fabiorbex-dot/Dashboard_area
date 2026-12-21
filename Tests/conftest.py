"""Shared fixtures — isolated SQLite DB per test session."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Must set before importing app settings/cache
os.environ["SECRET_KEY"] = "test-secret-key-32-characters-min!"
os.environ["BOOTSTRAP_ADMIN_PASSWORD"] = "test-admin-password-32-characters!"
os.environ["BOOTSTRAP_ADMIN_EMAIL"] = "admin@example.com"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["QUEUE_BACKEND"] = "memory"
os.environ["SEED_BOOTSTRAP_ADMIN"] = "false"
os.environ["LOG_JSON"] = "false"
os.environ["USE_LIVE_CONNECTORS"] = "false"

from app.core.config import get_settings
from app.core.security import hash_password
from db.models import Base, User
from db.session import reset_engine

get_settings.cache_clear()
reset_engine()


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        user = User(
            email="admin@example.com",
            password_hash=hash_password("test-admin-password-32-characters!"),
            role="admin",
            tenant_id="tenant-test",
            is_active=True,
        )
        session.add(user)
        await session.commit()
        yield session
    await engine.dispose()
