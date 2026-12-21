"""Analysis job persistence with tenant isolation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import AnalysisJob


async def create_job(
    session: AsyncSession,
    *,
    tenant_id: str,
    owner_id: uuid.UUID,
    aoi: dict[str, Any],
) -> AnalysisJob:
    job = AnalysisJob(
        tenant_id=tenant_id,
        owner_id=owner_id,
        status="queued",
        aoi=aoi,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    return job


async def get_job_for_tenant(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    tenant_id: str,
) -> AnalysisJob | None:
    result = await session.execute(
        select(AnalysisJob).where(
            AnalysisJob.id == job_id,
            AnalysisJob.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


async def mark_job_running(session: AsyncSession, job_id: uuid.UUID) -> AnalysisJob | None:
    job = await session.get(AnalysisJob, job_id)
    if job is None:
        return None
    job.status = "running"
    await session.commit()
    await session.refresh(job)
    return job


async def complete_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    *,
    result: dict[str, Any],
) -> AnalysisJob | None:
    job = await session.get(AnalysisJob, job_id)
    if job is None:
        return None
    job.status = "completed"
    job.result = result
    job.error = None
    await session.commit()
    await session.refresh(job)
    return job


async def fail_job(session: AsyncSession, job_id: uuid.UUID, *, error: str) -> AnalysisJob | None:
    job = await session.get(AnalysisJob, job_id)
    if job is None:
        return None
    job.status = "failed"
    # Avoid leaking secrets from unexpected exception text
    job.error = error[:2000]
    await session.commit()
    await session.refresh(job)
    return job


async def count_jobs_since(
    session: AsyncSession,
    *,
    tenant_id: str,
    since: datetime,
) -> int:
    result = await session.execute(
        select(func.count())
        .select_from(AnalysisJob)
        .where(
            AnalysisJob.tenant_id == tenant_id,
            AnalysisJob.created_at >= since,
        )
    )
    return int(result.scalar_one())


async def count_jobs_last_24h(session: AsyncSession, *, tenant_id: str) -> int:
    since = datetime.now(UTC) - timedelta(hours=24)
    return await count_jobs_since(session, tenant_id=tenant_id, since=since)
