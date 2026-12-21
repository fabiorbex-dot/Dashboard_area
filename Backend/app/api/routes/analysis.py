"""Analysis job API — validates AOI, persists job, enqueues worker, reports."""

from __future__ import annotations

import asyncio
import uuid
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, require_roles
from app.core.config import get_settings
from app.core.http_client import safe_get_bytes
from app.core.logging_utils import get_logger
from app.core.signed_urls import create_report_download_token
from app.schemas.aoi import AOIRequest
from app.services import evidence as evidence_service
from app.services import jobs as job_service
from app.services import reports as report_service
from dashboard_engine.modules import modules_catalog
from db.session import get_session
from workers.queue import get_queue

_ALLOWED_OVERLAY_LAYERS = frozenset({"ndvi", "ndwi", "nbr", "mndwi"})


class EvidenceActiveBody(BaseModel):
    active: bool = Field(description="Turn evidence on/off; points are never deleted")


router = APIRouter(prefix="/analysis", tags=["analysis"])
log = get_logger("dac.analysis")
_memory_job_tasks: set[asyncio.Task] = set()


@router.post("/jobs", status_code=status.HTTP_202_ACCEPTED)
async def create_job(
    body: AOIRequest,
    principal: Annotated[Principal, Depends(require_roles("ente", "privato", "admin"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, str]:
    settings = get_settings()
    used = await job_service.count_jobs_last_24h(session, tenant_id=principal.tenant_id)
    if used >= settings.max_jobs_per_tenant_day:
        log.warning(
            "job_quota_exceeded",
            extra={"tenant_id": principal.tenant_id, "used": used},
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="tenant job quota exceeded",
            headers={"Retry-After": "3600"},
        )

    job = await job_service.create_job(
        session,
        tenant_id=principal.tenant_id,
        owner_id=uuid.UUID(principal.user_id),
        aoi=body.model_dump(),
    )
    from app.core.metrics import incr

    incr("jobs_queued_total")
    # memory queue is process-local: run in-API (do not also enqueue — avoids double process)
    if settings.queue_backend == "memory":
        from workers.processor import process_analysis_job

        task = asyncio.create_task(process_analysis_job(str(job.id)))
        _memory_job_tasks.add(task)
        task.add_done_callback(_memory_job_tasks.discard)
    else:
        await get_queue().enqueue(str(job.id))
    log.info(
        "job_queued",
        extra={"job_id": str(job.id), "tenant_id": principal.tenant_id},
    )
    return {"job_id": str(job.id), "status": job.status}


@router.get("/modules")
async def list_modules() -> dict[str, Any]:
    return {"modules": modules_catalog()}


@router.get("/jobs/{job_id}")
async def get_job(
    job_id: str,
    principal: Annotated[Principal, Depends(require_roles("ente", "privato", "viewer", "admin"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    job = await _load_job(session, job_id, principal.tenant_id)
    payload: dict[str, Any] = {
        "id": str(job.id),
        "status": job.status,
        "aoi": job.aoi,
        "report": _report_meta(job),
    }
    if job.status == "completed" and job.result is not None:
        payload["result"] = job.result
        rows = await evidence_service.list_evidence(
            session, job_id=job.id, tenant_id=principal.tenant_id
        )
        payload["evidence"] = evidence_service.rows_to_dicts(rows)
    if job.status == "failed" and job.error:
        payload["error"] = job.error
    return payload


@router.get("/jobs/{job_id}/evidence")
async def get_evidence(
    job_id: str,
    principal: Annotated[Principal, Depends(require_roles("ente", "privato", "viewer", "admin"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    job = await _load_job(session, job_id, principal.tenant_id)
    rows = await evidence_service.list_evidence(
        session, job_id=job.id, tenant_id=principal.tenant_id
    )
    return {"job_id": str(job.id), "evidence": evidence_service.rows_to_dicts(rows)}


@router.get("/jobs/{job_id}/map-overlay")
async def get_map_overlay(
    job_id: str,
    principal: Annotated[Principal, Depends(require_roles("ente", "privato", "viewer", "admin"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    layer: Annotated[str, Query(description="ndvi|ndwi|nbr|mndwi")] = "ndvi",
) -> Response:
    """AOI-clipped index preview PNG (Planetary Computer crop via SSRF allowlist)."""
    layer_key = layer.strip().lower()
    if layer_key not in _ALLOWED_OVERLAY_LAYERS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid layer")
    job = await _load_job(session, job_id, principal.tenant_id)
    if job.status != "completed" or not isinstance(job.result, dict):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="job not ready")
    ctx = (job.result.get("context_summary") or {}) if isinstance(job.result, dict) else {}
    layers = ctx.get("map_layers") if isinstance(ctx.get("map_layers"), dict) else {}
    spec = layers.get(layer_key) if isinstance(layers.get(layer_key), dict) else None
    if not spec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="overlay not available")
    item_id = spec.get("item_id")
    bbox = spec.get("bbox") or ctx.get("bbox")
    if not item_id or not isinstance(bbox, list) or len(bbox) < 4:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="overlay scene missing (offline or no STAC item)",
        )
    settings = get_settings()
    west, south, east, north = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
    # Aspect-correct crop (square 128px caused a thin stretched strip on the map).
    max_px = max(64, min(int(settings.connector_raster_max_px), 256))
    span_x = max(east - west, 1e-6)
    span_y = max(north - south, 1e-6)
    if span_x >= span_y:
        width_px = max_px
        height_px = max(32, int(round(max_px * span_y / span_x)))
    else:
        height_px = max_px
        width_px = max(32, int(round(max_px * span_x / span_y)))
    bb = ",".join(f"{v:.5f}" for v in (west, south, east, north))
    expr = quote(str(spec.get("expression") or ""), safe="")
    rescale = str(spec.get("rescale") or "0,1")
    cmap = quote(str(spec.get("colormap_name") or "viridis"), safe="")
    collection = quote(str(spec.get("collection") or "sentinel-2-l2a"), safe="")
    item = quote(str(item_id), safe="")
    url = (
        f"https://planetarycomputer.microsoft.com/api/data/v1/item/crop/"
        f"{bb}/{width_px}x{height_px}.png"
        f"?collection={collection}&item={item}"
        f"&assets=B02&asset_as_band=true&expression={expr}"
        f"&rescale={rescale}&colormap_name={cmap}"
    )
    try:
        png = await safe_get_bytes(
            url,
            timeout=settings.connector_timeout_seconds,
            max_bytes=settings.connector_max_download_bytes,
        )
    except Exception as exc:
        log.warning("map_overlay_failed err=%s layer=%s", type(exc).__name__, layer_key)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="overlay upstream failed",
        ) from exc
    return Response(
        content=png,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Overlay-Layer": layer_key,
            "X-Overlay-Tipo": str(spec.get("tipo") or "preview"),
        },
    )


@router.patch("/jobs/{job_id}/evidence/{stable_id}")
async def patch_evidence_active(
    job_id: str,
    stable_id: str,
    body: EvidenceActiveBody,
    principal: Annotated[Principal, Depends(require_roles("ente", "privato", "admin"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    if not stable_id or len(stable_id) > 32 or "/" in stable_id or ".." in stable_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid id")
    job = await _load_job(session, job_id, principal.tenant_id)
    row = await evidence_service.set_evidence_active(
        session,
        job_id=job.id,
        tenant_id=principal.tenant_id,
        stable_id=stable_id,
        active=body.active,
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="evidence not found")
    log.info(
        "evidence_toggled",
        extra={"job_id": str(job.id), "stable_id": stable_id, "active": body.active},
    )
    return evidence_service.rows_to_dicts([row])[0]


@router.post("/jobs/{job_id}/report", status_code=status.HTTP_201_CREATED)
async def create_report(
    job_id: str,
    principal: Annotated[Principal, Depends(require_roles("ente", "privato", "admin"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    job = await _load_job(session, job_id, principal.tenant_id)
    try:
        job = await report_service.generate_job_pdf(session, job)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="job not ready for report",
        ) from exc
    return _signed_report_response(job)


@router.get("/jobs/{job_id}/report")
async def get_report(
    job_id: str,
    principal: Annotated[Principal, Depends(require_roles("ente", "privato", "viewer", "admin"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    job = await _load_job(session, job_id, principal.tenant_id)
    if not job.pdf_object_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="report not found")
    return _signed_report_response(job)


def _signed_report_response(job) -> dict[str, Any]:
    settings = get_settings()
    token = create_report_download_token(
        job_id=job.id,
        tenant_id=job.tenant_id,
        object_key=job.pdf_object_key,
    )
    return {
        "job_id": str(job.id),
        "sha256": job.pdf_sha256,
        "generated_at": job.pdf_generated_at.isoformat() if job.pdf_generated_at else None,
        "expires_in_seconds": settings.storage_signed_url_ttl_seconds,
        "download_path": f"/api/v1/reports/download?token={token}",
    }


def _report_meta(job) -> dict[str, Any]:
    return {
        "available": bool(job.pdf_object_key),
        "sha256": job.pdf_sha256,
        "generated_at": job.pdf_generated_at.isoformat() if job.pdf_generated_at else None,
    }


async def _load_job(session: AsyncSession, job_id: str, tenant_id: str):
    try:
        uid = uuid.UUID(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found") from exc
    job = await job_service.get_job_for_tenant(session, job_id=uid, tenant_id=tenant_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found")
    return job
