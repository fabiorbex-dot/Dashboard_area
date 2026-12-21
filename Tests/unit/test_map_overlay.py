"""Map overlay endpoint: auth gating + PC crop proxy with mocked bytes."""

from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, patch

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
    os.environ["USE_LIVE_CONNECTORS"] = "false"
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
async def test_map_overlay_returns_png_when_item_present(client: AsyncClient) -> None:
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

    import asyncio

    body = None
    for _ in range(40):
        got = await client.get(f"/api/v1/analysis/jobs/{job_id}", headers=headers)
        body = got.json()
        if body["status"] in {"completed", "failed"}:
            break
        await asyncio.sleep(0.05)
    assert body is not None and body["status"] == "completed"

    # Inject a fake STAC item into stored result so overlay can fetch
    from uuid import UUID

    import db.session as db_session
    from db.models import AnalysisJob
    from sqlalchemy.orm.attributes import flag_modified

    async with db_session._session_factory() as session:
        job = await session.get(AnalysisJob, UUID(job_id))
        assert job is not None and isinstance(job.result, dict)
        result = dict(job.result)
        ctx = dict(result.get("context_summary") or {})
        layers = dict(ctx.get("map_layers") or {})
        layers["ndvi"] = {
            **(layers.get("ndvi") or {}),
            "item_id": "S2A_MSIL2A_FAKE",
            "collection": "sentinel-2-l2a",
            "bbox": ctx.get("bbox") or [18.0, 40.0, 18.1, 40.1],
            "expression": "(B08-B04)/(B08+B04)",
            "rescale": "0,0.9",
            "colormap_name": "rdylgn",
            "tipo": "preview",
            "label": "NDVI",
        }
        ctx["map_layers"] = layers
        result["context_summary"] = ctx
        job.result = result
        flag_modified(job, "result")
        await session.commit()

    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    with patch(
        "app.api.routes.analysis.safe_get_bytes",
        new=AsyncMock(return_value=fake_png),
    ) as mocked:
        overlay = await client.get(
            f"/api/v1/analysis/jobs/{job_id}/map-overlay?layer=ndvi",
            headers=headers,
        )
        assert overlay.status_code == 200
        assert overlay.headers["content-type"] == "image/png"
        assert overlay.content.startswith(b"\x89PNG")
        assert overlay.headers.get("x-overlay-layer") == "ndvi"
        assert overlay.headers.get("x-overlay-tipo") == "preview"
        mocked.assert_awaited_once()
        call_url = mocked.await_args.args[0]
        assert "planetarycomputer.microsoft.com" in call_url
        assert "S2A_MSIL2A_FAKE" in call_url
