"""Generate and attach screening PDF reports to analysis jobs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging_utils import get_logger
from dashboard_engine.connectors import meteo as meteo_conn
from dashboard_engine.report.pdf_builder import build_screening_pdf, utc_now_iso
from db.models import AnalysisJob
from storage_client.safe_fs import store_report_pdf

log = get_logger("dac.reports")


async def generate_job_pdf(session: AsyncSession, job: AnalysisJob) -> AnalysisJob:
    if job.status != "completed" or not job.result:
        raise ValueError("job not ready for report")

    result = dict(job.result or {})
    ctx = dict(result.get("context_summary") or {})
    panel = await _meteo_panel_for_pdf(ctx)
    if panel:
        ctx["meteo_panel"] = panel
        result["context_summary"] = ctx
    payload: dict[str, Any] = {
        "title": "Report territoriale predittivo",
        "job_id": str(job.id),
        "tenant_id": job.tenant_id,
        "generated_at": utc_now_iso(),
        "live": bool(ctx.get("live")),
        "aoi": job.aoi,
        "result": result,
    }
    pdf_bytes = build_screening_pdf(payload)
    settings = get_settings()
    stored = store_report_pdf(
        data=pdf_bytes,
        tenant_id=job.tenant_id,
        job_id=str(job.id),
        root=settings.storage_root,
    )
    job.pdf_object_key = stored.key
    job.pdf_sha256 = stored.sha256
    job.pdf_generated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(job)
    log.info(
        "pdf_stored",
        extra={"job_id": str(job.id), "tenant_id": job.tenant_id, "sha256": stored.sha256},
    )
    return job


async def _meteo_panel_for_pdf(ctx: dict[str, Any]) -> dict[str, Any] | None:
    """Fresh Open-Meteo panel for the PDF, with the job copy as fallback."""
    stored = ctx.get("meteo_panel") if isinstance(ctx.get("meteo_panel"), dict) else None
    lon, lat = ctx.get("lon"), ctx.get("lat")
    if lon is None or lat is None:
        return stored
    try:
        return await meteo_conn.fetch_meteo_panel(float(lon), float(lat))
    except Exception as exc:
        log.warning("pdf_meteo_panel_skip", extra={"error": str(exc)[:180]})
        return stored


async def get_job_for_report(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    tenant_id: str,
) -> AnalysisJob | None:
    job = await session.get(AnalysisJob, job_id)
    if job is None or job.tenant_id != tenant_id:
        return None
    return job
