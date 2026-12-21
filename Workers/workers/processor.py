"""Process a queued analysis job: connectors -> engine fusion -> evidence -> PDF."""

from __future__ import annotations

import uuid
from typing import Any

from app.core.logging_utils import get_logger
from app.core.secrets import redact_mapping
from app.services import evidence as evidence_service
from app.services import jobs as job_service
from app.services import reports as report_service
from dashboard_engine.connectors import build_analysis_context
from dashboard_engine.fusion import fuse_evidence
from db.models import AnalysisJob
from db.session import get_session_factory

log = get_logger("dac.worker")


async def process_analysis_job(job_id: str) -> dict[str, Any]:
    factory = get_session_factory()
    async with factory() as session:
        try:
            uid = uuid.UUID(job_id)
        except ValueError:
            log.warning("invalid_job_id")
            raise

        job = await session.get(AnalysisJob, uid)
        if job is None:
            log.warning("job_missing", extra={"job_id": job_id})
            raise LookupError("job not found")

        await job_service.mark_job_running(session, uid)
        context = await build_analysis_context(job.aoi or {})
        evidence = fuse_evidence(context)
        rows = await evidence_service.upsert_evidence_for_job(
            session,
            job_id=uid,
            tenant_id=job.tenant_id,
            points=evidence,
        )
        evidence_dicts = evidence_service.rows_to_dicts(rows)
        result = {
            "evidence": evidence_dicts,
            "context_summary": _public_context(context),
            "engine": {
                "modules_enabled": context.get("enabled_modules"),
                "thresholds": context.get("thresholds") or context.get("_thresholds_used"),
            },
            "disclaimer": (
                "Screening predittivo: non sostituisce piani di protezione civile "
                "ne perizie certificate. Soglie e indici EO da validare."
            ),
        }
        updated = await job_service.complete_job(session, uid, result=result)
        if updated is not None:
            try:
                updated = await report_service.generate_job_pdf(session, updated)
            except Exception as exc:
                log.warning("pdf_generation_failed err=%s", type(exc).__name__)
        log.info(
            "job_completed",
            extra={
                "job_id": job_id,
                "tenant_id": job.tenant_id,
                "evidence_n": len(evidence_dicts),
                "live": bool(context.get("live")),
                "pdf": bool(updated.pdf_object_key) if updated else False,
            },
        )
        return {"job_id": job_id, "status": updated.status if updated else "completed"}


def _public_context(context: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "lon",
        "lat",
        "bbox",
        "aoi_ring",
        "aoi_rings",
        "area_km2",
        "aoi_kind",
        "live",
        "tmax_c",
        "rain_mm",
        "wind_kmh",
        "ndvi",
        "ndvi_delta",
        "dndvi",
        "ndvi_zscore",
        "vci",
        "cdi",
        "ndwi",
        "nbr",
        "ndci",
        "chl",
        "chl_a_mg_m3",
        "chl_a_forecast_mg_m3",
        "egms_velocity",
        "egms",
        "era5_hydro",
        "ground_motion",
        "elevation_mean_m_approx",
        "isoipse_m_suggested",
        "flow_cells",
        "flow_lines",
        "contours",
        "hydro_overlay_png",
        "hydro_overlay_bounds",
        "hydro_bbox",
        "hydro_grid",
        "dem_pits",
        "dem",
        "istat",
        "meteo_history",
        "meteo_panel",
        "marine",
        "coast",
        "coastal_erosion",
        "runoff",
        "water_runoff",
        "mndwi",
        "dmndwi",
        "scs_runoff_mm",
        "twi_max",
        "hand_min_m",
        "map_layers",
        "fire_hotspots",
        "fire_weather",
        "burn",
        "sar",
        "osm",
        "enabled_modules",
        "thresholds",
        "sources",
        "partial_errors",
        "layers_provenance",
        "data_maturity",
        "data_maturity_badge",
    )
    snap = {k: context.get(k) for k in keys if k in context}
    return redact_mapping(snap)
