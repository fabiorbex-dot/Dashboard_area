"""Secure upload endpoints for EGMS CSV/GeoTIFF."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.api.deps import Principal, require_roles
from app.core.config import get_settings
from dashboard_engine.provenance.meta import LayerMeta
from dashboard_engine.provenance.raster_gate import is_analysis_ready
from dashboard_engine.provenance.sidecar import write_layer_meta
from storage_client.safe_fs import store_upload

router = APIRouter(prefix="/uploads", tags=["uploads"])

_ALLOWED = {
    "text/csv": {".csv", ".txt"},
    "text/plain": {".csv", ".txt"},
    "application/octet-stream": {".csv", ".txt", ".tif", ".tiff"},
    "image/tiff": {".tif", ".tiff"},
}


@router.post("/egms", status_code=status.HTTP_201_CREATED)
async def upload_egms(
    principal: Annotated[Principal, Depends(require_roles("ente", "privato", "admin"))],
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    settings = get_settings()
    filename = file.filename or "upload.bin"
    # Reject bare "fwi.tif" style names for uploads
    stem = Path(filename).stem.lower()
    if stem == "fwi" or stem.startswith("fwi.") or (
        "fwi" in stem.split("_")
        and "proxy" not in stem
        and "ufficiale" not in stem
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="nome file: usare fwi_ufficiale_effis_* o *_proxy_*; mai 'fwi' nudo",
        )
    content_type = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()

    if content_type not in _ALLOWED:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="type not allowed",
        )

    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="file too large",
        )
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="empty file")

    try:
        stored = store_upload(
            data=data,
            original_name=filename,
            tenant_id=principal.tenant_id,
            allowed_suffixes=_ALLOWED[content_type],
            root=settings.storage_root,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    suffix = Path(stored.absolute_path).suffix.lower()
    analysis_ready = False
    if suffix in {".tif", ".tiff"}:
        analysis_ready = is_analysis_ready(stored.absolute_path)
    tipo = "ufficiale" if analysis_ready else "proxy"
    meta = LayerMeta(
        layer=_layer_id_from_filename(filename, tipo=tipo),
        tipo=tipo,
        fonte="upload utente (EGMS/DEM)",
        data_riferimento=date.today(),
        crs="EPSG:32633" if analysis_ready else "N/A",
        unita="m" if "dem" in stem or "tinitaly" in stem else "misto",
        note=(
            "analysis-ready"
            if analysis_ready
            else "non usare in calcoli ufficiali finché non passa is_analysis_ready"
        ),
    )
    write_layer_meta(stored.absolute_path, meta)

    return {
        "object_key": stored.key,
        "sha256": stored.sha256,
        "analysis_ready": analysis_ready,
        "layer": meta.layer,
        "tipo": meta.tipo,
        "maturity_badge": (
            "Dato ufficiale" if analysis_ready else "Screening (proxy)"
        ),
    }


def _layer_id_from_filename(filename: str, *, tipo: str) -> str:
    stem = Path(filename).stem.lower().replace("-", "_")
    if "proxy" in stem or "ufficiale" in stem or "preview" in stem:
        return stem
    if "egms" in stem:
        return f"egms_{tipo}_upload"
    if "tinitaly" in stem or "dem" in stem:
        return f"dem_{tipo}_tinitaly_upload"
    return f"layer_{tipo}_upload"
