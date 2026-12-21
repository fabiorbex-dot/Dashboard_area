"""Persist evidence points: upsert by stable_id, toggle active, never delete."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dashboard_engine.fusion import EvidencePoint
from db.models import EvidencePointRow


async def upsert_evidence_for_job(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    tenant_id: str,
    points: list[EvidencePoint],
) -> list[EvidencePointRow]:
    """Insert/update evidence from fusion. Preserve active flag on existing rows."""
    existing = await session.execute(
        select(EvidencePointRow).where(
            EvidencePointRow.job_id == job_id,
            EvidencePointRow.tenant_id == tenant_id,
        )
    )
    by_stable = {row.stable_id: row for row in existing.scalars().all()}
    out: list[EvidencePointRow] = []
    seen_batch: set[str] = set()
    for p in points:
        if p.id in seen_batch:
            continue
        seen_batch.add(p.id)
        row = by_stable.get(p.id)
        if row is None:
            row = EvidencePointRow(
                job_id=job_id,
                tenant_id=tenant_id,
                stable_id=p.id,
                module=p.module,
                level=p.level,
                lon=p.lon,
                lat=p.lat,
                summary=p.summary[:500],
                active=True,
            )
            session.add(row)
            by_stable[p.id] = row
        else:
            row.module = p.module
            row.level = p.level
            row.lon = p.lon
            row.lat = p.lat
            row.summary = p.summary[:500]
            # active preserved
        out.append(row)
    await session.commit()
    for row in out:
        await session.refresh(row)
    return out


async def list_evidence(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    tenant_id: str,
) -> list[EvidencePointRow]:
    result = await session.execute(
        select(EvidencePointRow)
        .where(
            EvidencePointRow.job_id == job_id,
            EvidencePointRow.tenant_id == tenant_id,
        )
        .order_by(EvidencePointRow.module, EvidencePointRow.stable_id)
    )
    return list(result.scalars().all())


async def set_evidence_active(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    tenant_id: str,
    stable_id: str,
    active: bool,
) -> EvidencePointRow | None:
    result = await session.execute(
        select(EvidencePointRow).where(
            EvidencePointRow.job_id == job_id,
            EvidencePointRow.tenant_id == tenant_id,
            EvidencePointRow.stable_id == stable_id,
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        return None
    row.active = bool(active)
    await session.commit()
    await session.refresh(row)
    return row


def rows_to_dicts(rows: list[EvidencePointRow]) -> list[dict[str, Any]]:
    return [
        {
            "id": r.stable_id,
            "module": r.module,
            "level": r.level,
            "lon": r.lon,
            "lat": r.lat,
            "summary": r.summary,
            "active": r.active,
        }
        for r in rows
    ]
