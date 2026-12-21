"""DEM via Planetary Computer COP DEM (+ optional Tinitaly file path)."""

from __future__ import annotations

import math
from typing import Any
from urllib.parse import quote

from app.core.config import get_settings
from app.core.http_client import safe_get_bytes
from app.core.logging_utils import get_logger
from dashboard_engine.connectors.png_sample import (
    decode_png_rgba_or_l,
    mean_luminance_png,
    rescale_luma_to_range,
)
from dashboard_engine.connectors.stac import feature_summary, stac_search
from dashboard_engine.connectors.reference_store import load_json, safe_cache_key, save_json
from dashboard_engine.hydrology import HydroThresholds, analyze_dem_grid, elevation_grid_from_luma
from dashboard_engine.thresholds import get_thresholds
from storage_client.safe_fs import safe_resolve

log = get_logger("dac.connectors.dem")

_DEM_LO, _DEM_HI = 0.0, 500.0
# Align with HTML loadContours: ~30 m cells, cap max(W,H) at 1100.
_HYDRO_MAX_PX = 1100
# Bump when isoipse/flow geometry changes; old local files are ignored.
_HYDRO_CACHE_ALGO = "cop30-1100-acc200-iso5-v1"


async def fetch_dem_summary(
    bbox: list[float],
    *,
    tinitaly_object_key: str | None = None,
    ring: list[list[float]] | None = None,
    rings: list[list[list[float]]] | None = None,
    cache_key: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    tinitaly_meta = None
    if tinitaly_object_key:
        tinitaly_meta = _tinitaly_file_meta(tinitaly_object_key)

    cached = _load_hydro_cache(cache_key)
    if cached is not None:
        if tinitaly_meta is not None:
            cached["tinitaly"] = tinitaly_meta
        log.info(
            "hydro_local_hit",
            extra={
                "key": cache_key,
                "contours": len(cached.get("contours") or []),
                "grid": cached.get("hydro_grid"),
            },
        )
        return cached

    from dashboard_engine.aoi_geom import sample_window

    full_bb = [float(x) for x in bbox[:4]]
    mask_rings: list[list[list[float]]] = []
    if rings:
        mask_rings = [r for r in rings if isinstance(r, list) and len(r) >= 3]
    elif ring and len(ring) >= 3:
        mask_rings = [ring]
    # Scalar elevation preview can stay on a compact window; hydrology needs full AOI.
    sample_bb = sample_window(full_bb, half_deg=0.12)
    features = await stac_search(
        collections=["cop-dem-glo-30"],
        bbox=full_bb,
        limit=24,
    )
    summary = feature_summary(features)
    elevation_m = None
    elev_min = elev_max = None
    isoipse_m: list[int] = []
    hydro: dict[str, Any] = {
        "dem_pits": [],
        "flow_cells": 0,
        "flow_lines": [],
        "contours": [],
        "hotspots": [],
        "hydro_overlay_png": None,
        "hydro_overlay_bounds": None,
    }

    # Mean elevation from compact window (threshold-friendly)
    item_id = summary.get("latest_id")
    if item_id:
        elevation_m = await _sample_mean_elevation(sample_bb, str(item_id), settings)

    # Full-AOI hydro grid: merge every overlapping COP30 item (HTML loadContours).
    hydro_bb = full_bb
    width, height = _hydro_grid_size(hydro_bb, max_px=_HYDRO_MAX_PX)
    if features and width >= 3 and height >= 3:
        try:
            grid = await _mosaic_dem_elevation_grid(
                features,
                bbox=hydro_bb,
                width=width,
                height=height,
                settings=settings,
            )
            finite = [v for v in grid if v is not None and not (isinstance(v, float) and math.isnan(v))]
            if finite:
                elev_min = round(min(finite), 1)
                elev_max = round(max(finite), 1)
                base = int(elev_min // 25 * 25)
                top = int(elev_max // 25 * 25) + 25
                isoipse_m = list(range(base, top + 1, 25))
                if mask_rings:
                    grid = _mask_grid_outside_rings(
                        grid, width, height, hydro_bb, mask_rings
                    )
                th = get_thresholds()
                # Fixed HTML thresholds: TH.acc=200, TH.pit=1, max 60 pits.
                hydro = analyze_dem_grid(
                    grid,
                    width=width,
                    height=height,
                    bbox=hydro_bb,
                    thresholds=HydroThresholds(
                        pit_depth_m=th.pit_depth_m,
                        accumulation_cells=float(th.acc_cells),
                        max_pits=th.max_pits,
                        contour_step_m=5.0,
                        contour_major_m=25.0,
                    ),
                )
        except Exception as exc:
            log.warning("dem_hydro_failed err=%s", type(exc).__name__)

    out = {
        "source": "planetary-computer/cop-dem-glo-30",
        "tinitaly": tinitaly_meta,
        "stac": summary,
        "elevation_mean_m_approx": elevation_m,
        "elevation_min_m_approx": elev_min,
        "elevation_max_m_approx": elev_max,
        "isoipse_m_suggested": isoipse_m,
        "dem_pits": hydro.get("dem_pits") or [],
        "flow_cells": hydro.get("flow_cells", 0),
        "flow_lines": hydro.get("flow_lines") or [],
        "contours": hydro.get("contours") or [],
        "hydro_overlay_png": hydro.get("hydro_overlay_png"),
        "hydro_overlay_bounds": hydro.get("hydro_overlay_bounds"),
        "hydro_bbox": hydro_bb,
        "hydro_grid": {"width": width if features else 0, "height": height if features else 0},
        "hydro": hydro,
        "note": (
            "Isoipse (5 m / maestre 25 m) + deflusso/depressioni stile HTML "
            "(griglia ~30 m cap 1100 px, acc=200, mosaico COP DEM preview). "
            "Tinitaly INGV: file opzionale in Storage (ufficiale se analysis-ready)."
        ),
    }
    log.info(
        "dem_ok",
        extra={
            "tiles": summary.get("count", 0),
            "pits": len(out["dem_pits"]),
            "grid": f"{width}x{height}",
            "contours": len(out["contours"] or []),
        },
    )
    _save_hydro_cache(cache_key, out)
    return out


def _load_hydro_cache(cache_key: str | None) -> dict[str, Any] | None:
    key = safe_cache_key(cache_key)
    if key is None:
        return None
    doc = load_json("hydro", key)
    if not doc or doc.get("algo") != _HYDRO_CACHE_ALGO:
        return None
    payload = doc.get("payload")
    if not isinstance(payload, dict):
        return None
    if not payload.get("contours") and not payload.get("hydro_overlay_png"):
        return None
    return payload


def _save_hydro_cache(cache_key: str | None, payload: dict[str, Any]) -> None:
    key = safe_cache_key(cache_key)
    if key is None:
        return
    if not payload.get("contours") and not payload.get("hydro_overlay_png"):
        return
    save_json("hydro", key, {"algo": _HYDRO_CACHE_ALGO, "payload": payload})


def _hydro_grid_size(bbox: list[float], *, max_px: int = _HYDRO_MAX_PX) -> tuple[int, int]:
    """Aspect-correct grid ~30 m cells, capped like HTML loadContours."""
    west, south, east, north = (float(x) for x in bbox[:4])
    lat0 = (south + north) / 2.0
    span_x_m = abs(east - west) * 111_320.0 * max(math.cos(math.radians(lat0)), 0.2)
    span_y_m = abs(north - south) * 110_540.0
    width = max(2, int(round(span_x_m / 30.0)))
    height = max(2, int(round(span_y_m / 30.0)))
    scale = min(1.0, float(max_px) / max(width, height, 1))
    width = max(32, int(round(width * scale)))
    height = max(32, int(round(height * scale)))
    return width, height


async def _sample_mean_elevation(
    sample_bb: list[float],
    item_id: str,
    settings: Any,
) -> float | None:
    px = max(64, min(int(settings.connector_raster_max_px), 128))
    bb = ",".join(f"{v:.5f}" for v in sample_bb)
    path = (
        f"https://planetarycomputer.microsoft.com/api/data/v1/item/crop/"
        f"{bb}/{px}x{px}.png"
        f"?collection=cop-dem-glo-30&item={quote(item_id, safe='')}"
        f"&assets=data&rescale={_DEM_LO},{_DEM_HI}&resampling=bilinear"
    )
    try:
        png = await safe_get_bytes(
            path,
            timeout=max(settings.connector_timeout_seconds, 45),
            max_bytes=settings.connector_max_download_bytes,
        )
    except Exception as exc:
        log.warning("dem_mean_sample_failed err=%s", type(exc).__name__)
        return None
    luma = mean_luminance_png(png)
    if luma is None:
        return None
    return round(rescale_luma_to_range(luma, _DEM_LO, _DEM_HI), 1)


async def _mosaic_dem_elevation_grid(
    features: list[dict[str, Any]],
    *,
    bbox: list[float],
    width: int,
    height: int,
    settings: Any,
) -> list[float | None]:
    """Merge COP30 item crops into one elevation grid (HTML multi-tile fill)."""
    n = width * height
    grid: list[float | None] = [None] * n
    bb = ",".join(f"{v:.5f}" for v in bbox[:4])
    filled = 0
    for feat in features:
        item_id = feat.get("id")
        if not item_id:
            continue
        path = (
            f"https://planetarycomputer.microsoft.com/api/data/v1/item/crop/"
            f"{bb}/{width}x{height}.png"
            f"?collection=cop-dem-glo-30&item={quote(str(item_id), safe='')}"
            f"&assets=data&rescale={_DEM_LO},{_DEM_HI}&resampling=bilinear"
        )
        png: bytes | None = None
        for attempt in range(3):
            try:
                png = await safe_get_bytes(
                    path,
                    timeout=max(settings.connector_timeout_seconds, 60),
                    max_bytes=settings.connector_max_download_bytes,
                )
                break
            except Exception as exc:
                log.warning(
                    "dem_tile_retry item=%s attempt=%s err=%s",
                    str(item_id)[:40],
                    attempt + 1,
                    type(exc).__name__,
                )
        if png is None:
            continue
        try:
            _w, _h, rows, mode = decode_png_rgba_or_l(png)
            tile, tw, th = elevation_grid_from_luma(
                rows, mode=mode, lo=_DEM_LO, hi=_DEM_HI
            )
        except Exception as exc:
            log.warning("dem_tile_decode_failed err=%s", type(exc).__name__)
            continue
        if tw != width or th != height or len(tile) != n:
            log.warning(
                "dem_tile_size_mismatch got=%sx%s expect=%sx%s",
                tw,
                th,
                width,
                height,
            )
            continue
        # Fill only empty cells (and opaque LA pixels already mapped to None)
        for i, v in enumerate(tile):
            if v is None:
                continue
            if grid[i] is None:
                grid[i] = v
                filled += 1
    log.info("dem_mosaic_filled", extra={"cells": filled, "n": n, "items": len(features)})
    return grid


def _mask_grid_outside_rings(
    grid: list[float | None],
    width: int,
    height: int,
    bbox: list[float],
    rings: list[list[list[float]]],
) -> list[float | None]:
    """Set cells outside all AOI exterior rings to None (MultiPolygon / isole)."""
    polys: list[list[list[float]]] = []
    for ring in rings:
        pts = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
        if len(pts) >= 3:
            polys.append(pts)
    if not polys:
        return grid
    out = list(grid)
    west, south, east, north = (float(x) for x in bbox[:4])
    for y in range(height):
        lat = north - (y + 0.5) / height * (north - south)
        for x in range(width):
            lon = west + (x + 0.5) / width * (east - west)
            i = y * width + x
            if out[i] is None:
                continue
            if not any(_point_in_ring(lon, lat, pts) for pts in polys):
                out[i] = None
    return out


def _point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    """Ray-casting point-in-polygon (lon/lat ring)."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        intersect = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-15) + xi
        )
        if intersect:
            inside = not inside
        j = i
    return inside


def _tinitaly_file_meta(object_key: str) -> dict[str, Any]:
    settings = get_settings()
    path = safe_resolve(settings.storage_root, object_key)
    if not path.is_file():
        raise ValueError("tinitaly object not found")
    suffix = path.suffix.lower()
    if suffix not in {".tif", ".tiff", ".asc", ".txt"}:
        raise ValueError("unsupported tinitaly format")
    ready = False
    gate = "formato non GeoTIFF — solo registrazione"
    crs = None
    if suffix in {".tif", ".tiff"}:
        from dashboard_engine.provenance.raster_gate import is_analysis_ready

        ready = is_analysis_ready(path)
        gate = (
            "analysis-ready"
            if ready
            else "rifiutato come input analitico (serve CRS + float/nodata; uint8=preview)"
        )
        if ready:
            try:
                import rasterio

                with rasterio.open(path) as src:
                    crs = str(src.crs) if src.crs else None
            except Exception:
                crs = None
    return {
        "source": "tinitaly-ingv-file",
        "object_key": object_key,
        "bytes": path.stat().st_size,
        "format": suffix,
        "status": "registered",
        "analysis_ready": ready,
        "analysis_gate": gate,
        "crs": crs,
    }
