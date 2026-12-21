"""EO indices: EDO CDI (ufficiale predittivo) + monitoraggio NDVI suite + altri proxy."""

from __future__ import annotations

import math
from typing import Any
from urllib.parse import quote

from app.core.config import get_settings
from app.core.http_client import safe_get_bytes
from app.core.logging_utils import get_logger
from dashboard_engine.connectors import cmems_chl as chl_conn
from dashboard_engine.connectors import edo_drought as edo_conn
from dashboard_engine.connectors import fire_weather as fw_conn
from dashboard_engine.connectors import firms_hotspots as firms_conn
from dashboard_engine.aoi_geom import sample_window
from dashboard_engine.connectors.png_sample import mean_luminance_png, rescale_luma_to_range
from dashboard_engine.connectors import scene_pin
from dashboard_engine.connectors.stac import feature_summary, recent_datetime_range, stac_search

log = get_logger("dac.connectors.eo")

_NDVI_LO, _NDVI_HI = 0.0, 0.9
_NDWI_LO, _NDWI_HI = -0.6, 0.4
_NBR_LO, _NBR_HI = -0.3, 0.8
_SAR_LO, _SAR_HI = -25.0, 0.0


async def fetch_eo_indices(
    bbox: list[float],
    *,
    cache_key: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    # Full AOI for discovery / FIRMS / EFFIS; compact window for PNG scalar samples
    sample_bb = sample_window(bbox)
    pin = await scene_pin.ensure_s2(cache_key, bbox)
    scalars = (pin or {}).get("scalars") if isinstance((pin or {}).get("scalars"), dict) else {}
    optical_ready = bool(
        pin and pin.get("reused") and "ndvi" in scalars and "ndwi" in scalars and "nbr" in scalars
    )

    if optical_ready and pin is not None:
        item_id = pin.get("item_id")
        summary = {
            "count": 1,
            "latest_id": item_id,
            "latest_datetime": pin.get("datetime"),
            "eo_cloud_cover": pin.get("cloud"),
            "mosaic_search_id": pin.get("mosaic_search_id"),
            "scene_pin": "reused",
        }
        veg = _veg_from_scalars(scalars)
        ndwi = scalars.get("ndwi")
        nbr = scalars.get("nbr")
    else:
        item_id, summary, hist_feats = await _discover_s2(sample_bb, pin)
        ndwi = nbr = None
        veg = await _ndvi_monitoring_suite(sample_bb, item_id, hist_feats)
        if item_id:
            ndwi = await _sample_s2(
                sample_bb, item_id, "(B03-B08)/(B03+B08-2000)", _NDWI_LO, _NDWI_HI
            )
            nbr = await _sample_s2(
                sample_bb, item_id, "(B8A-B12)/(B8A+B12-2000)", _NBR_LO, _NBR_HI
            )
        if cache_key and pin and pin.get("item_id"):
            await scene_pin.merge_s2_scalars(
                cache_key,
                {
                    "ndvi": veg.get("ndvi"),
                    "ndvi_hist": veg.get("ndvi_hist"),
                    "ndvi_delta": veg.get("ndvi_delta"),
                    "ndvi_zscore": veg.get("ndvi_zscore"),
                    "vci": veg.get("vci"),
                    "series_n": veg.get("series_n"),
                    "series_ids": veg.get("series_ids"),
                    "ndwi": ndwi,
                    "nbr": nbr,
                },
            )

    from dashboard_engine.connectors import effis_burnt as effis_ba

    burn = await effis_ba.fetch_effis_burnt_areas(bbox)
    sar = await _fetch_sar_vv(sample_bb, cache_key=cache_key)
    drought = await edo_conn.fetch_edo_drought(sample_bb)
    chl = await chl_conn.fetch_cmems_chlorophyll(bbox)
    fire = await firms_conn.fetch_firms_hotspots(bbox)
    # Fire weather at AOI centroid
    clon = (float(bbox[0]) + float(bbox[2])) / 2.0
    clat = (float(bbox[1]) + float(bbox[3])) / 2.0
    try:
        fire_wx = await fw_conn.fetch_fire_weather(clon, clat)
    except Exception as exc:
        log.warning("fire_weather_failed err=%s", type(exc).__name__)
        fire_wx = fw_conn.offline_fire_weather_stub(lon=clon, lat=clat)
        fire_wx["partial_error"] = type(exc).__name__

    out = {
        "source": "edo-cems+cmems+firms+planetary-computer",
        "stac": summary,
        "cdi": drought,
        "ndvi": veg.get("ndvi"),
        "ndvi_hist": veg.get("ndvi_hist"),
        "ndvi_delta": veg.get("ndvi_delta"),
        "dndvi": veg.get("ndvi_delta"),
        "ndvi_zscore": veg.get("ndvi_zscore"),
        "vci": veg.get("vci"),
        "ndvi_series_n": veg.get("series_n"),
        "vegetation_monitoring": veg,
        "ndwi": ndwi,
        "nbr": nbr,
        "chl": chl,
        "chl_a_mg_m3": chl.get("chl_a_mg_m3"),
        "chl_a_forecast_mg_m3": chl.get("chl_a_forecast_mg_m3"),
        # Compat: ex-NDCI slot ora punta a Chl-a CMEMS (mg/m3), non indice S2
        "ndci": chl.get("chl_a_mg_m3"),
        "fire": fire,
        "fire_weather": fire_wx,
        "burn": burn,
        "sar": sar,
        "resolution_note": (
            f"FIRMS ufficiale; KBDI/Fosberg proxy; CDI EDO; CMEMS Chl-a; "
            f"NDVI/VCI preview S2 {settings.connector_raster_max_px}px"
        ),
    }
    log.info(
        "eo_ok",
        extra={
            "scenes": summary.get("count", 0),
            "cdi": (drought or {}).get("cdi_class"),
            "vci": veg.get("vci"),
            "chl": chl.get("chl_a_mg_m3"),
            "firms": fire.get("count"),
            "kbdi": fire_wx.get("kbdi"),
        },
    )
    return out


def _veg_from_scalars(scalars: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": "planetary-computer-s2-preview",
        "tipo": "preview",
        "product": "ndvi_proxy_s2_preview",
        "ndvi": scalars.get("ndvi"),
        "ndvi_hist": scalars.get("ndvi_hist"),
        "ndvi_delta": scalars.get("ndvi_delta"),
        "ndvi_zscore": scalars.get("ndvi_zscore"),
        "vci": scalars.get("vci"),
        "series_n": scalars.get("series_n"),
        "series_ids": scalars.get("series_ids") or [],
        "scene_pin": "reused",
        "note": (
            "Monitoraggio NDVI/dNDVI/z-score/VCI da scena S2 già importata; "
            "si aggiorna solo con una scena utile più recente"
        ),
    }


async def _discover_s2(
    sample_bb: list[float],
    pin: dict[str, Any] | None,
) -> tuple[str | None, dict[str, Any], list[dict[str, Any]]]:
    """Use the pinned item when present; otherwise live STAC (no cache key)."""
    if pin and pin.get("item_id"):
        item_id = str(pin["item_id"])
        hist_ids = [str(x) for x in (pin.get("hist_ids") or []) if x]
        hist_feats = [{"id": hid, "properties": {"datetime": ""}} for hid in hist_ids]
        summary = {
            "count": len(hist_ids) or 1,
            "latest_id": item_id,
            "latest_datetime": pin.get("datetime"),
            "eo_cloud_cover": pin.get("cloud"),
            "mosaic_search_id": pin.get("mosaic_search_id"),
            "scene_pin": "refreshed",
        }
        return item_id, summary, hist_feats

    features = await stac_search(
        collections=["sentinel-2-l2a"],
        bbox=sample_bb,
        limit=12,
        datetime_range=recent_datetime_range(days=60),
        query={"eo:cloud_cover": {"lt": 40}},
    )
    features_sorted = sorted(
        features,
        key=lambda f: (f.get("properties") or {}).get("eo:cloud_cover", 100),
    )
    summary = feature_summary(features_sorted)
    item_id = features_sorted[0].get("id") if features_sorted else summary.get("latest_id")
    if features_sorted and item_id:
        summary["latest_id"] = item_id
        summary["eo_cloud_cover"] = (features_sorted[0].get("properties") or {}).get(
            "eo:cloud_cover"
        )
    hist_features = await stac_search(
        collections=["sentinel-2-l2a"],
        bbox=sample_bb,
        limit=16,
        datetime_range=recent_datetime_range(days=365),
        query={"eo:cloud_cover": {"lt": 40}},
    )
    hist_sorted = sorted(
        hist_features,
        key=lambda f: (f.get("properties") or {}).get("datetime") or "",
    )
    summary["scene_pin"] = "live"
    return (str(item_id) if item_id else None), summary, hist_sorted


async def _ndvi_monitoring_suite(
    bbox: list[float],
    current_id: str | None,
    hist_sorted: list[dict[str, Any]],
) -> dict[str, Any]:
    """NDVI, dNDVI, z-score, VCI da serie S2 preview (proxy/screening).

    CLMS NDVI 300m ufficiale richiede auth CDSE per il download asset;
    finché non c'è credential, la serie S2 resta etichettata proxy/preview.
    """
    values: list[float] = []
    ids_used: list[str] = []
    # Prefer chronological sample: up to 8 older + current
    candidates: list[str] = []
    for feat in hist_sorted:
        fid = feat.get("id")
        if fid and fid not in candidates:
            candidates.append(str(fid))
    if current_id and str(current_id) not in candidates:
        candidates.append(str(current_id))
    elif current_id:
        # ensure current is last
        candidates = [c for c in candidates if c != str(current_id)] + [str(current_id)]

    # Cap network: sample last N scenes (includes current)
    sample_ids = candidates[-8:]
    for sid in sample_ids:
        val = await _sample_s2(
            bbox, sid, "(B08-B04)/(B08+B04-2000)", _NDVI_LO, _NDVI_HI
        )
        if val is not None:
            values.append(float(val))
            ids_used.append(sid)

    ndvi = values[-1] if values else None
    ndvi_hist = values[-2] if len(values) >= 2 else (values[0] if values else None)
    ndvi_delta = None
    if ndvi is not None and ndvi_hist is not None and len(values) >= 2:
        ndvi_delta = round(float(ndvi) - float(ndvi_hist), 4)

    zscore = None
    vci = None
    if values:
        mean = sum(values) / len(values)
        if len(values) >= 3:
            var = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
            std = math.sqrt(var)
            if std > 1e-6 and ndvi is not None:
                zscore = round((float(ndvi) - mean) / std, 4)
        vmin, vmax = min(values), max(values)
        if ndvi is not None and (vmax - vmin) > 1e-6:
            # VCI classico (Kogan): 0–100
            vci = round(100.0 * (float(ndvi) - vmin) / (vmax - vmin), 2)
        elif ndvi is not None:
            vci = 50.0

    return {
        "source": "planetary-computer-s2-preview",
        "tipo": "preview",
        "product": "ndvi_proxy_s2_preview",
        "ndvi": ndvi,
        "ndvi_hist": ndvi_hist,
        "ndvi_delta": ndvi_delta,
        "ndvi_zscore": zscore,
        "vci": vci,
        "series_n": len(values),
        "series_ids": ids_used,
        "note": (
            "Monitoraggio NDVI/dNDVI/z-score/VCI da preview S2; "
            "non sostituisce CLMS NDVI ufficiale (CDSE auth)"
        ),
    }


async def _fetch_sar_vv(
    bbox: list[float],
    *,
    cache_key: str | None = None,
) -> dict[str, Any]:
    pin = await scene_pin.ensure_s1(cache_key, bbox)
    if pin and pin.get("reused") and pin.get("vv_ready"):
        return {
            "source": "sentinel-1-rtc",
            "stac": {
                "count": 1,
                "latest_id": pin.get("item_id"),
                "latest_datetime": pin.get("datetime"),
                "scene_pin": "reused",
            },
            "vv_db_approx": pin.get("vv_db_approx"),
        }
    if pin and pin.get("item_id"):
        item_id = str(pin["item_id"])
        summary = {
            "count": 1,
            "latest_id": item_id,
            "latest_datetime": pin.get("datetime"),
            "scene_pin": "refreshed" if not pin.get("reused") else "reused",
        }
    else:
        features = await stac_search(
            collections=["sentinel-1-rtc"],
            bbox=bbox,
            limit=6,
            datetime_range=recent_datetime_range(days=60),
        )
        summary = feature_summary(features)
        summary["scene_pin"] = "live"
        item_id = summary.get("latest_id")
    vv = None
    if item_id:
        vv = await _sample_expression(
            bbox,
            str(item_id),
            collection="sentinel-1-rtc",
            expression="10*log10(vv)",
            lo=_SAR_LO,
            hi=_SAR_HI,
            extra="assets=vv&asset_as_band=true",
        )
    if cache_key and pin and pin.get("item_id"):
        await scene_pin.merge_s1_sample(cache_key, vv)
    return {
        "source": "sentinel-1-rtc",
        "stac": summary,
        "vv_db_approx": vv,
    }


async def _sample_s2(
    bbox: list[float],
    item_id: str,
    expression: str,
    lo: float,
    hi: float,
) -> float | None:
    return await _sample_expression(
        bbox,
        item_id,
        collection="sentinel-2-l2a",
        expression=expression,
        lo=lo,
        hi=hi,
        extra="assets=B02&asset_as_band=true",
    )


async def _sample_expression(
    bbox: list[float],
    item_id: str,
    *,
    collection: str,
    expression: str,
    lo: float,
    hi: float,
    extra: str,
) -> float | None:
    settings = get_settings()
    px = settings.connector_raster_max_px
    bb = ",".join(f"{v:.5f}" for v in bbox)
    expr = quote(expression, safe="")
    url = (
        f"https://planetarycomputer.microsoft.com/api/data/v1/item/crop/"
        f"{bb}/{px}x{px}.png"
        f"?collection={quote(collection, safe='')}"
        f"&item={quote(str(item_id), safe='')}"
        f"&{extra}&expression={expr}"
        f"&rescale={lo},{hi}&colormap_name=gray"
    )
    try:
        png = await safe_get_bytes(
            url,
            timeout=settings.connector_timeout_seconds,
            max_bytes=settings.connector_max_download_bytes,
        )
        luma = mean_luminance_png(png)
        if luma is None:
            return None
        return round(rescale_luma_to_range(luma, lo, hi), 4)
    except Exception as exc:
        log.warning("eo_preview_failed err=%s", type(exc).__name__)
        return None
