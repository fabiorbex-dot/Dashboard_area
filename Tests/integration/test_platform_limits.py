"""Rate limit middleware + tenant job quota."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.metrics import reset as reset_metrics
from app.core.rate_limit import limiter
from app.core.security import hash_password
from app.main import create_app
from db.models import Base, User
from db.session import get_session


@pytest_asyncio.fixture
async def client(tmp_path, monkeypatch) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path))
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "10000")
    monkeypatch.setenv("MAX_JOBS_PER_TENANT_DAY", "2")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    get_settings.cache_clear()
    limiter.reset()
    reset_metrics()

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        session.add(
            User(
                email="admin@example.com",
                password_hash=hash_password("test-admin-password-32-characters!"),
                role="admin",
                tenant_id="tenant-test",
                is_active=True,
            )
        )
        await session.commit()

    app = create_app()

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = _override_session

    import db.session as db_session
    from workers import queue as queue_mod

    db_session._engine = engine
    db_session._session_factory = factory
    queue_mod._memory_queue.clear()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()
    get_settings.cache_clear()
    limiter.reset()
    await engine.dispose()


async def _token(client: AsyncClient) -> str:
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "test-admin-password-32-characters!"},
    )
    assert r.status_code == 200
    return r.json()["access_token"]


@pytest.mark.asyncio
async def test_health_and_metrics(client: AsyncClient) -> None:
    h = await client.get("/api/v1/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    m = await client.get("/api/v1/metrics")
    assert m.status_code == 200
    assert "counters" in m.json()


@pytest.mark.asyncio
async def test_job_quota_per_tenant(client: AsyncClient) -> None:
    token = await _token(client)
    headers = {"Authorization": f"Bearer {token}"}
    ring = [[18.0, 40.0], [18.1, 40.0], [18.1, 40.1], [18.0, 40.1], [18.0, 40.0]]
    body = {"kind": "polygon", "polygon": {"coordinates": ring}}

    for _ in range(2):
        r = await client.post("/api/v1/analysis/jobs", json=body, headers=headers)
        assert r.status_code == 202, r.text

    blocked = await client.post("/api/v1/analysis/jobs", json=body, headers=headers)
    assert blocked.status_code == 429
    assert "quota" in blocked.json()["detail"].lower()


@pytest.mark.asyncio
async def test_rate_limit_middleware(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path))
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    monkeypatch.setenv("QUEUE_BACKEND", "memory")
    get_settings.cache_clear()
    limiter.reset()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        codes = []
        for _ in range(5):
            r = await ac.get("/api/v1/analysis/modules")
            codes.append(r.status_code)
    assert 429 in codes
    assert codes.count(200) + codes.count(429) == 5
    get_settings.cache_clear()
    limiter.reset()
