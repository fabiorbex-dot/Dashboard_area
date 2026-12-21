"""API integration: login, create job, worker processes via memory queue."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.main import create_app
from db.models import Base, User
from db.session import get_session


@pytest_asyncio.fixture
async def client(tmp_path) -> AsyncIterator[AsyncClient]:
    import os

    from app.core.config import get_settings

    os.environ["STORAGE_ROOT"] = str(tmp_path)
    get_settings.cache_clear()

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

    # Point worker session factory at the same in-memory engine via patch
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
    await engine.dispose()


@pytest.mark.asyncio
async def test_login_and_me(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "test-admin-password-32-characters!"},
    )
    assert r.status_code == 200
    tokens = r.json()
    assert "access_token" in tokens

    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "admin@example.com"
    assert me.json()["tenant_id"] == "tenant-test"


@pytest.mark.asyncio
async def test_refresh_replaces_expired_access(client: AsyncClient) -> None:
    from datetime import UTC, datetime, timedelta

    import jwt

    from app.core.config import get_settings

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "test-admin-password-32-characters!"},
    )
    assert login.status_code == 200
    tokens = login.json()
    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    user_id = me.json()["id"]
    settings = get_settings()
    expired = jwt.encode(
        {
            "sub": user_id,
            "type": "access",
            "role": "admin",
            "tenant_id": "tenant-test",
            "iat": datetime.now(UTC) - timedelta(minutes=20),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        settings.secret_key.get_secret_value(),
        algorithm=settings.algorithm,
    )
    rejected = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired}"},
    )
    assert rejected.status_code == 401
    assert rejected.json()["detail"] == "invalid token"

    refreshed = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["access_token"]
    assert new_tokens["refresh_token"]
    again = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_tokens['access_token']}"},
    )
    assert again.status_code == 200
    assert again.json()["email"] == "admin@example.com"

    bad = await client.post("/api/v1/auth/refresh", json={"refresh_token": "not-a-valid-refresh-token"})
    assert bad.status_code == 401
    assert bad.json()["detail"] == "invalid token"


@pytest.mark.asyncio
async def test_job_lifecycle(client: AsyncClient) -> None:
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "test-admin-password-32-characters!"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ring = [[18.0, 40.0], [18.1, 40.0], [18.1, 40.1], [18.0, 40.1], [18.0, 40.0]]
    created = await client.post(
        "/api/v1/analysis/jobs",
        headers=headers,
        json={"kind": "polygon", "polygon": {"coordinates": ring}},
    )
    assert created.status_code == 202
    job_id = created.json()["job_id"]
    uuid.UUID(job_id)

    # memory backend processes in-API via create_task — poll until done
    body = None
    for _ in range(40):
        got = await client.get(f"/api/v1/analysis/jobs/{job_id}", headers=headers)
        assert got.status_code == 200
        body = got.json()
        if body["status"] in {"completed", "failed"}:
            break
        await asyncio.sleep(0.05)
    assert body is not None
    assert body["status"] == "completed"
    assert "result" in body
    assert "evidence" in body["result"]
    assert body["report"]["available"] is True
    assert "evidence" in body
    assert isinstance(body["evidence"], list)
    assert body["evidence"], "offline context should yield at least one evidence"

    ctx = (body.get("result") or {}).get("context_summary") or {}
    assert isinstance(ctx.get("aoi_ring"), list) and len(ctx["aoi_ring"]) >= 4
    assert isinstance(ctx.get("map_layers"), dict)
    assert "ndvi" in ctx["map_layers"]

    # Offline: map-overlay needs a STAC item_id → 404 scene missing (not auth failure)
    overlay = await client.get(
        f"/api/v1/analysis/jobs/{job_id}/map-overlay?layer=ndvi",
        headers=headers,
    )
    assert overlay.status_code == 404
    assert "overlay" in overlay.json()["detail"].lower() or "scene" in overlay.json()["detail"].lower()

    bad_layer = await client.get(
        f"/api/v1/analysis/jobs/{job_id}/map-overlay?layer=not-a-layer",
        headers=headers,
    )
    assert bad_layer.status_code == 400

    ev_id = body["evidence"][0]["id"]
    toggled = await client.patch(
        f"/api/v1/analysis/jobs/{job_id}/evidence/{ev_id}",
        headers=headers,
        json={"active": False},
    )
    assert toggled.status_code == 200
    assert toggled.json()["active"] is False

    report = await client.get(f"/api/v1/analysis/jobs/{job_id}/report", headers=headers)
    assert report.status_code == 200
    download_path = report.json()["download_path"]
    assert download_path.startswith("/api/v1/reports/download?token=")

    pdf = await client.get(download_path)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF")
