"""Erosione costiera — monitoraggio MNDWI (CoastSat-like) + predittivo mare Open-Meteo.

Monitoraggio: linea costa proxy via MNDWI Sentinel-2 (PC preview), metodo
allineato a CoastSat (Vos et al.) — non e' un prodotto CoastSat ufficiale
per l'Italia (WebGIS CoastSat non copre Mediterraneo/IT).

Predittivo: previsione moto ondoso Open-Meteo Marine (Hs, swell, ore di mare
mosso) incrociata col segnale MNDWI/dMNDWI.

README: SAR/erosione costiera storico + delta; qui delta MNDWI × mare mosso.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlencode

from app.core.config import get_settings
from app.core.http_client import safe_get_bytes, safe_get_json
from app.core.logging_utils import get_logger
from dashboard_engine.connectors import scene_pin
from dashboard_engine.connectors.png_sample import mean_luminance_png, rescale_luma_to_range
from dashboard_engine.connectors.stac import feature_summary, recent_datetime_range, stac_search

log = get_logger("dac.connectors.coast")

_MARINE = "https://marine-api.open-meteo.com/v1/marine"
_MNDWI_LO, _MNDWI_HI = -0.6, 0.6


async def fetch_coastal_erosion(
    bbox: list[float],
    *,
    lon: float | None = None,
    lat: float | None = None,
    cache_key: str | None = None,
) -> dict[str, Any]:
    west, south, east, north = (float(x) for x in bbox[:4])
    if lon is None:
        lon = (west + east) / 2.0
    if lat is None:
        lat = (south + north) / 2.0

    # Prefer coastal/offshore sample for MNDWI (Ionian bias for Nardo)
    sample_lon = east - (east - west) * 0.15
    sample_lat = south + (north - south) * 0.25
    mon = await _mndwi_monitoring(bbox, cache_key=cache_key)
    marine = await _marine_rough_forecast(float(sample_lon), float(sample_lat))
    pack = correlate_coastal_erosion(mon, marine)

    out = {
        "source": "s2-mndwi+open-meteo-marine",
        "product": "coastal_erosion_proxy_mndwi_marine",
        "tipo": "proxy",
        "label": "Erosione costiera — MNDWI CoastSat-like × mare mosso Open-Meteo",
        "monitoring": mon,
        "predictive": marine,
        "correlation": pack,
        "sample_point": {"lon": round(sample_lon, 5), "lat": round(sample_lat, 5)},
        "note": (
            "Monitoraggio: MNDWI S2 preview (metodo CoastSat-like), non dataset "
            "CoastSat ufficiale IT. Predittivo: forecast onde Open-Meteo."
        ),
    }
    log.info(
        "coast_ok",
        extra={
            "mndwi": mon.get("mndwi"),
            "dmndwi": mon.get("dmndwi"),
            "wave_max": marine.get("wave_height_max_7d_m"),
            "sev": pack.get("severity"),
        },
    )
    return out


def correlate_coastal_erosion(
    monitoring: dict[str, Any] | None,
    marine: dict[str, Any] | None,
) -> dict[str, Any]:
    mon = monitoring or {}
    mar = marine or {}
    mndwi = mon.get("mndwi")
    dmndwi = mon.get("dmndwi")
    wave_now = mar.get("wave_height_m")
    wave_max = mar.get("wave_height_max_7d_m")
    rough_hours = mar.get("rough_sea_hours_hs_ge_1_5")
    swell_max = mar.get("swell_wave_height_max_7d_m")

    water_advance = dmndwi is not None and float(dmndwi) >= 0.08
    wet_signal = mndwi is not None and float(mndwi) >= 0.05
    rough_now = wave_now is not None and float(wave_now) >= 1.5
    rough_fc = (wave_max is not None and float(wave_max) >= 2.0) or (
        rough_hours is not None and int(rough_hours) >= 12
    )
    swell_high = swell_max is not None and float(swell_max) >= 1.5

    monitoring_active = bool(water_advance or wet_signal)
    predictive_active = bool(rough_fc or rough_now or swell_high)
    combined = monitoring_active and predictive_active

    severity = 0
    if monitoring_active:
        severity = 1
    if predictive_active:
        severity = max(severity, 2)
    if combined:
        severity = 3
    if combined and (
        (wave_max is not None and float(wave_max) >= 3.0)
        or (rough_hours is not None and int(rough_hours) >= 24)
    ):
        severity = 4

    drivers: list[str] = []
    if water_advance:
        drivers.append("dMNDWI_acqua_avanzo")
    if wet_signal:
        drivers.append("MNDWI_alto")
    if rough_now:
        drivers.append("mare_mosso_attuale")
    if rough_fc:
        drivers.append("forecast_mare_mosso")
    if swell_high:
        drivers.append("swell_elevato")

    return {
        "monitoring_active": monitoring_active,
        "predictive_active": predictive_active,
        "combined": combined,
        "severity": severity,
        "drivers": drivers,
        "note": "Screening erosione costiera; non sostituisce rilievi batimetrici/topo",
    }


async def _mndwi_monitoring(
    bbox: list[float],
    *,
    cache_key: str | None = None,
) -> dict[str, Any]:
    """CoastSat-like: MNDWI current vs older scene (proxy/preview S2)."""
    from dashboard_engine.aoi_geom import sample_window

    sample_bb = sample_window(bbox)
    pin = await scene_pin.ensure_s2(cache_key, bbox)
    scalars = (pin or {}).get("scalars") if isinstance((pin or {}).get("scalars"), dict) else {}
    if pin and pin.get("reused") and "mndwi" in scalars:
        return {
            "product": "shoreline_proxy_mndwi_s2",
            "tipo": "preview",
            "method": "CoastSat-like MNDWI (B03-B11)/(B03+B11)",
            "mndwi": scalars.get("mndwi"),
            "mndwi_hist": scalars.get("mndwi_hist"),
            "dmndwi": scalars.get("dmndwi"),
            "current_id": pin.get("item_id"),
            "hist_id": scalars.get("coast_hist_id"),
            "stac": {
                "latest_id": pin.get("item_id"),
                "latest_datetime": pin.get("datetime"),
                "scene_pin": "reused",
            },
            "fonte": "Planetary Computer Sentinel-2 L2A preview PNG",
            "scene_pin": "reused",
            "note": (
                "Proxy/preview sulla scena S2 già importata; "
                "si aggiorna solo con una scena utile più recente. "
                "Non prodotto ufficiale CoastSat Italia."
            ),
        }
    if pin and pin.get("item_id"):
        current_id = str(pin["item_id"])
        hist_ids = [str(x) for x in (pin.get("hist_ids") or []) if x and str(x) != current_id]
        hist_id = hist_ids[0] if hist_ids else None
        mndwi = await _sample_mndwi(sample_bb, current_id)
        mndwi_hist = await _sample_mndwi(sample_bb, hist_id) if hist_id else None
        dmndwi = None
        if mndwi is not None and mndwi_hist is not None:
            dmndwi = round(float(mndwi) - float(mndwi_hist), 4)
        if cache_key:
            await scene_pin.merge_s2_scalars(
                cache_key,
                {
                    "mndwi": mndwi,
                    "mndwi_hist": mndwi_hist,
                    "dmndwi": dmndwi,
                    "coast_hist_id": hist_id,
                },
            )
        return {
            "product": "shoreline_proxy_mndwi_s2",
            "tipo": "preview",
            "method": "CoastSat-like MNDWI (B03-B11)/(B03+B11)",
            "mndwi": mndwi,
            "mndwi_hist": mndwi_hist,
            "dmndwi": dmndwi,
            "current_id": current_id,
            "hist_id": hist_id,
            "stac": {
                "latest_id": current_id,
                "latest_datetime": pin.get("datetime"),
                "scene_pin": "refreshed",
            },
            "fonte": "Planetary Computer Sentinel-2 L2A preview PNG",
            "scene_pin": "refreshed",
            "note": (
                "Proxy/preview ≤256px; accuratezza tipica SDS ~10–15 m (letteratura CoastSat). "
                "Non prodotto ufficiale CoastSat Italia."
            ),
        }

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
    hist_features = await stac_search(
        collections=["sentinel-2-l2a"],
        bbox=sample_bb,
        limit=12,
        datetime_range=recent_datetime_range(days=365),
        query={"eo:cloud_cover": {"lt": 40}},
    )
    hist_sorted = sorted(
        hist_features,
        key=lambda f: (f.get("properties") or {}).get("datetime") or "",
    )
    current_id = features_sorted[0].get("id") if features_sorted else None
    hist_id = hist_sorted[0].get("id") if hist_sorted else None
    if current_id and hist_id and current_id == hist_id and len(hist_sorted) > 1:
        for feat in hist_sorted:
            fid = feat.get("id")
            if fid and fid != current_id:
                hist_id = fid
                break

    mndwi = None
    mndwi_hist = None
    if current_id:
        mndwi = await _sample_mndwi(sample_bb, str(current_id))
    if hist_id:
        mndwi_hist = await _sample_mndwi(sample_bb, str(hist_id))

    dmndwi = None
    if mndwi is not None and mndwi_hist is not None:
        dmndwi = round(float(mndwi) - float(mndwi_hist), 4)

    return {
        "product": "shoreline_proxy_mndwi_s2",
        "tipo": "preview",
        "method": "CoastSat-like MNDWI (B03-B11)/(B03+B11)",
        "mndwi": mndwi,
        "mndwi_hist": mndwi_hist,
        "dmndwi": dmndwi,
        "current_id": current_id,
        "hist_id": hist_id,
        "stac": feature_summary(features_sorted),
        "fonte": "Planetary Computer Sentinel-2 L2A preview PNG",
        "note": (
            "Proxy/preview ≤256px; accuratezza tipica SDS ~10–15 m (letteratura CoastSat). "
            "Non prodotto ufficiale CoastSat Italia."
        ),
    }


async def _marine_rough_forecast(lon: float, lat: float) -> dict[str, Any]:
    settings = get_settings()
    query = urlencode(
        {
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "hourly": "wave_height,wave_direction,wave_period,swell_wave_height,sea_level_height_msl",
            "daily": "wave_height_max,swell_wave_height_max",
            "forecast_days": "7",
            "timezone": "Europe/Rome",
        }
    )
    data = await safe_get_json(
        f"{_MARINE}?{query}", timeout=settings.connector_timeout_seconds
    )
    if not isinstance(data, dict):
        raise ValueError("marine payload invalid")
    hourly = data.get("hourly") or {}
    daily = data.get("daily") or {}
    wh = [float(x) for x in (hourly.get("wave_height") or []) if x is not None]
    swell = [float(x) for x in (hourly.get("swell_wave_height") or []) if x is not None]
    wh_max_daily = [float(x) for x in (daily.get("wave_height_max") or []) if x is not None]
    swell_max_daily = [
        float(x) for x in (daily.get("swell_wave_height_max") or []) if x is not None
    ]
    rough_hours = sum(1 for v in wh if v >= 1.5)
    very_rough = sum(1 for v in wh if v >= 2.5)
    return {
        "product": "marine_rough_sea_proxy_open_meteo",
        "tipo": "proxy",
        "fonte": "Open-Meteo Marine forecast",
        "wave_height_m": wh[0] if wh else None,
        "wave_direction_deg": (hourly.get("wave_direction") or [None])[0],
        "wave_period_s": (hourly.get("wave_period") or [None])[0],
        "wave_height_max_7d_m": round(max(wh_max_daily), 2) if wh_max_daily else (
            round(max(wh), 2) if wh else None
        ),
        "swell_wave_height_max_7d_m": round(max(swell_max_daily), 2)
        if swell_max_daily
        else (round(max(swell), 2) if swell else None),
        "rough_sea_hours_hs_ge_1_5": rough_hours,
        "very_rough_hours_hs_ge_2_5": very_rough,
        "sea_level_height_msl_m": (hourly.get("sea_level_height_msl") or [None])[0],
        "forecast_days": len(wh_max_daily) or None,
        "note": "Predittivo mare mosso; risoluzione ~5 km, cautela sotto costa",
    }


async def _sample_mndwi(bbox: list[float], item_id: str) -> float | None:
    settings = get_settings()
    px = settings.connector_raster_max_px
    bb = ",".join(f"{v:.5f}" for v in bbox)
    # MNDWI ≈ (Green-SWIR)/(Green+SWIR) = (B03-B11)/(B03+B11)
    expr = quote("(B03-B11)/(B03+B11-2000)", safe="")
    url = (
        f"https://planetarycomputer.microsoft.com/api/data/v1/item/crop/"
        f"{bb}/{px}x{px}.png"
        f"?collection=sentinel-2-l2a"
        f"&item={quote(str(item_id), safe='')}"
        f"&assets=B02&asset_as_band=true&expression={expr}"
        f"&rescale={_MNDWI_LO},{_MNDWI_HI}&colormap_name=gray"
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
        return round(rescale_luma_to_range(luma, _MNDWI_LO, _MNDWI_HI), 4)
    except Exception as exc:
        log.warning("mndwi_preview_failed err=%s", type(exc).__name__)
        return None


def offline_coastal_erosion_stub(*, lon: float, lat: float) -> dict[str, Any]:
    mon = {
        "product": "shoreline_proxy_mndwi_s2",
        "tipo": "preview",
        "mndwi": 0.12,
        "mndwi_hist": 0.02,
        "dmndwi": 0.10,
        "note": "offline stub",
    }
    mar = {
        "product": "marine_rough_sea_proxy_open_meteo",
        "tipo": "proxy",
        "wave_height_m": 1.8,
        "wave_height_max_7d_m": 2.6,
        "swell_wave_height_max_7d_m": 1.7,
        "rough_sea_hours_hs_ge_1_5": 18,
        "very_rough_hours_hs_ge_2_5": 6,
        "note": "offline stub",
    }
    return {
        "source": "coast-offline",
        "product": "coastal_erosion_proxy_mndwi_marine",
        "tipo": "proxy",
        "label": "Erosione costiera (offline stub)",
        "monitoring": mon,
        "predictive": mar,
        "correlation": correlate_coastal_erosion(mon, mar),
        "sample_point": {"lon": lon, "lat": lat},
        "generated_at": datetime.now(UTC).isoformat(),
    }
