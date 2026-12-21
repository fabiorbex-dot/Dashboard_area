"""Report PDF download via short-lived signed token."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.core.logging_utils import get_logger
from app.core.signed_urls import decode_report_download_token
from storage_client.safe_fs import safe_resolve

router = APIRouter(prefix="/reports", tags=["reports"])
log = get_logger("dac.reports")


@router.get("/download")
async def download_report(token: str = Query(min_length=20, max_length=4096)) -> FileResponse:
    try:
        claims = decode_report_download_token(token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or expired token",
        ) from exc

    settings = get_settings()
    try:
        path = safe_resolve(settings.storage_root, str(claims["object_key"]))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="bad key") from exc

    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="report not found")

    # Ensure tenant prefix matches claim (defense in depth)
    expected_prefix = f"tenants/{claims['tenant_id']}/reports/"
    if not str(claims["object_key"]).startswith(expected_prefix):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")

    log.info(
        "pdf_download",
        extra={"job_id": claims.get("sub"), "tenant_id": claims.get("tenant_id")},
    )
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"report-{claims['sub']}.pdf",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )
