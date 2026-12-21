"""EDO/CEMS Combined Drought Indicator (CDI) + companion anomalies via WCS.

Fonte ufficiale: https://drought.emergency.copernicus.eu/
WCS: https://drought.emergency.copernicus.eu/api/wcs (coverageID=cdiad|fpanv|smian)

CDI integra SPI (precipitazione), SMA (umidità suolo) e anomalia FAPAR (verde
vegetazione) — azione predittiva/early-warning sulla vegetazione agricola.
Classi (factsheet CDIv4.1.1): 0 none, 1 watch, 2 warning, 3 alert,
4 recovery, 5 temp. soil moisture recovery, 6 temp. vegetation recovery.

Nota: i GeoTIFF WCS sono uint8 categorici (non float analysis-ready);
la predittività operativa nasce da CDI x meteo locale in fusion.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import numpy as np

from app.core.config import get_settings
from app.core.http_client import safe_get_bytes
from app.core.logging_utils import get_logger

log = get_logger("dac.connectors.edo_cdi")

_EDO_WCS = "https://drought.emergency.copernicus.eu/api/wcs"
_MAX_BYTES = 2_500_000

# Factsheet CDIv4.1.1 Table 1
CDI_CLASSES: dict[int, dict[str, str]] = {
    0: {"code": "none", "label": "No drought — condizioni normali"},
    1: {"code": "watch", "label": "Watch — deficit precipitazioni (SPI)"},
    2: {"code": "warning", "label": "Warning — anomalia umidità suolo (SMA≤-1)"},
    3: {"code": "alert", "label": "Alert — anomalia vegetazione (FAPAR≤-1)"},
    4: {"code": "recovery", "label": "Recovery — ritorno verso condizioni normali"},
    5: {
        "code": "sm_recovery",
        "label": "Temporary soil moisture recovery",
    },
    6: {
        "code": "veg_recovery",
        "label": "Temporary vegetation recovery",
    },
}

_DROUGHT_ACTIVE = frozenset({1, 2, 3})
_SEVERITY_RANK = {0: 0, 4: 0, 5: 1, 6: 1, 1: 2, 2: 3, 3: 4}


async def fetch_edo_drought(bbox: list[float]) -> dict[str, Any]:
    """Scarica CDI (+ fpanv/smian) sull'AOI e riduce a moda/frazioni."""
    settings = get_settings()
    timeout = settings.connector_timeout_seconds
    west, south, east, north = (float(x) for x in bbox[:4])
    # piccolo padding minimo se bbox degenera
    if east - west < 0.05:
        west, east = west - 0.05, east + 0.05
    if north - south < 0.05:
        south, north = south - 0.05, north + 0.05

    errors: list[str] = []
    cdi = await _fetch_coverage_stats(
        "cdiad",
        west,
        south,
        east,
        north,
        timeout=timeout,
        nodata_values=(),
        errors=errors,
    )
    fpanv = await _fetch_coverage_stats(
        "fpanv",
        west,
        south,
        east,
        north,
        timeout=timeout,
        nodata_values=(),
        errors=errors,
    )
    smian = await _fetch_coverage_stats(
        "smian",
        west,
        south,
        east,
        north,
        timeout=timeout,
        nodata_values=(255,),
        errors=errors,
    )

    mode = cdi.get("mode")
    meta = CDI_CLASSES.get(int(mode), {}) if mode is not None else {}
    drought_active = bool(mode is not None and int(mode) in _DROUGHT_ACTIVE)
    out = {
        "source": "edo-cems",
        "product": "cdi_ufficiale_edo",
        "tipo": "ufficiale",
        "label": "EDO Combined Drought Indicator (CEMS) — predittivo/early-warning",
        "endpoint": _EDO_WCS,
        "license": "© European Commission — credit EDO/CEMS",
        "cdi_class": mode,
        "cdi_code": meta.get("code"),
        "cdi_label": meta.get("label"),
        "cdi_drought_active": drought_active,
        "cdi_severity": _SEVERITY_RANK.get(int(mode), 0) if mode is not None else 0,
        "cdi_class_share": cdi.get("share") or {},
        "cdi_pixels": cdi.get("pixels") or 0,
        "fapar_anomaly": {
            "product": "fapar_anomaly_ufficiale_edo",
            "tipo": "ufficiale",
            "mode": fpanv.get("mode"),
            "share": fpanv.get("share") or {},
            "pixels": fpanv.get("pixels") or 0,
            "note": (
                "Anomalia FAPAR EDO (input CDI); classi WCS uint8 — "
                "non NDVI continuo CLMS"
            ),
        },
        "sma_anomaly": {
            "product": "sma_anomaly_ufficiale_edo",
            "tipo": "ufficiale",
            "mode": smian.get("mode"),
            "share": smian.get("share") or {},
            "pixels": smian.get("pixels") or 0,
            "note": "Soil Moisture Index Anomaly EDO (input CDI); nodata tipico 255",
        },
        "partial_layer_errors": errors,
        "note": (
            "CDI ufficiale decadal (SPI×SMA×FAPAR). Predittività locale: "
            "incrocio con meteo Open-Meteo in fusion. GeoTIFF categorico uint8."
        ),
    }
    log.info(
        "edo_cdi_ok",
        extra={"cdi_class": mode, "drought": drought_active, "errors": len(errors)},
    )
    return out


async def _fetch_coverage_stats(
    coverage_id: str,
    west: float,
    south: float,
    east: float,
    north: float,
    *,
    timeout: float,
    nodata_values: tuple[int, ...],
    errors: list[str],
) -> dict[str, Any]:
    try:
        raw = await _wcs_get_coverage(
            coverage_id, west, south, east, north, timeout=timeout
        )
        return _raster_mode_share(raw, nodata_values=nodata_values)
    except Exception as exc:
        errors.append(f"{coverage_id}:{type(exc).__name__}")
        log.warning("edo_wcs_failed cov=%s err=%s", coverage_id, type(exc).__name__)
        return {}


async def _wcs_get_coverage(
    coverage_id: str,
    west: float,
    south: float,
    east: float,
    north: float,
    *,
    timeout: float,
) -> bytes:
    params = [
        ("map", "DO_WCS"),
        ("SERVICE", "WCS"),
        ("VERSION", "2.0.0"),
        ("REQUEST", "GetCoverage"),
        ("coverageID", coverage_id),
        ("format", "image/tiff"),
        ("SUBSET", f"Long({west:.5f},{east:.5f})"),
        ("SUBSET", f"Lat({south:.5f},{north:.5f})"),
    ]
    url = f"{_EDO_WCS}?{urlencode(params)}"
    raw = await safe_get_bytes(url, timeout=timeout, max_bytes=_MAX_BYTES)
    if raw[:4] not in (b"II*\x00", b"MM\x00*") and b"Exception" in raw[:500]:
        raise ValueError("edo_wcs_exception")
    if raw[:4] not in (b"II*\x00", b"MM\x00*"):
        raise ValueError("edo_wcs_not_geotiff")
    return raw


def _raster_mode_share(
    raw: bytes, *, nodata_values: tuple[int, ...]
) -> dict[str, Any]:
    from rasterio.io import MemoryFile

    with MemoryFile(raw) as mem:
        with mem.open() as ds:
            arr = ds.read(1)
    flat = np.asarray(arr).ravel()
    if nodata_values:
        mask = np.ones(flat.shape, dtype=bool)
        for nd in nodata_values:
            mask &= flat != nd
        flat = flat[mask]
    if flat.size == 0:
        return {"mode": None, "share": {}, "pixels": 0}
    counts = Counter(int(v) for v in flat.tolist())
    total = sum(counts.values())
    mode = max(counts.items(), key=lambda kv: kv[1])[0]
    share = {str(k): round(v / total, 4) for k, v in sorted(counts.items())}
    return {"mode": mode, "share": share, "pixels": int(total)}


def offline_edo_drought_stub(*, lon: float, lat: float) -> dict[str, Any]:
    """Deterministic offline fallback — no live EDO."""
    return {
        "source": "edo-cems-offline",
        "product": "cdi_ufficiale_edo",
        "tipo": "ufficiale",
        "label": "EDO CDI (offline stub)",
        "cdi_class": 0,
        "cdi_code": "none",
        "cdi_label": CDI_CLASSES[0]["label"],
        "cdi_drought_active": False,
        "cdi_severity": 0,
        "cdi_class_share": {"0": 1.0},
        "cdi_pixels": 0,
        "fapar_anomaly": {
            "product": "fapar_anomaly_ufficiale_edo",
            "tipo": "ufficiale",
            "mode": 0,
            "share": {},
            "pixels": 0,
        },
        "sma_anomaly": {
            "product": "sma_anomaly_ufficiale_edo",
            "tipo": "ufficiale",
            "mode": 0,
            "share": {},
            "pixels": 0,
        },
        "note": "offline fallback — nessun CDI live",
        "aoi_hint": {"lon": lon, "lat": lat},
        "generated_at": datetime.now(UTC).isoformat(),
    }
