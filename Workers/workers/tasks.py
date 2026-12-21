"""Worker task stubs — real queue wiring comes with Infrastructure."""

from __future__ import annotations

from typing import Any

from dashboard_engine.fusion import fuse_evidence


def run_analysis_job(job_id: str, context: dict[str, Any]) -> dict[str, Any]:
    """Execute fusion for a job. Called by queue consumer (RQ/Celery/arq)."""
    if not job_id or len(job_id) > 64:
        raise ValueError("invalid job_id")
    evidence = fuse_evidence(context)
    return {
        "job_id": job_id,
        "status": "completed",
        "evidence": [
            {
                "id": e.id,
                "lon": e.lon,
                "lat": e.lat,
                "level": e.level,
                "module": e.module,
                "summary": e.summary,
                "active": e.active,
            }
            for e in evidence
        ],
    }
