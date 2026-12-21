"""CMEMS chlorophyll-a — monitoraggio Ocean Colour + predittivo Med MFC BGC.

Fonti ufficiali Copernicus Marine Service (WMTS GetFeatureInfo, senza auth):
- Monitoraggio L4 gap-free (fallback L3): OCEANCOLOUR_MED_BGC_L4/L3_NRT
- Predittivo: MEDSEA_ANALYSISFORECAST_BGC_006_014 (Med MFC BGC, chl)

Unita': mg m^-3. La predittivita' operativa nasce da forecast Chl x meteo/moto
ondoso in fusion (README: NCDI/clorofilla acque marine x scena aggiornata).
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from app.core.config import get_settings
from app.core.http_client import safe_get_json
from app.core.logging_utils import get_logger

log = get_logger("dac.connectors.cmems_chl")

_WMTS = "https://wmts.marine.copernicus.eu/teroWmts/"
_TILE_Z = 8
# Surface-ish depth used by Med BGC WMTS (m, positive down in some encodings)
_FC_ELEVATION = "1.0182366371154785"

_L4_TMPL = (
    "OCEANCOLOUR_MED_BGC_L4_NRT_009_142/"
    "cmems_obs-oc_med_bgc-plankton_nrt_l4-gapfree-multi-1km_P1D_{ym}/CHL"
)
_L3_TMPL = (
    "OCEANCOLOUR_MED_BGC_L3_NRT_009_141/"
    "cmems_obs-oc_med_bgc-plankton_nrt_l3-multi-1km_P1D_{ym}/CHL"
)
_FC_TMPL = (
    "MEDSEA_ANALYSISFORECAST_BGC_006_014/"
    "cmems_mod_med_bgc-pft_anfc_4.2km_P1D-m_{ym}/chl"
)


async def fetch_cmems_chlorophyll(
    bbox: list[float],
    *,
    lon: float | None = None,
    lat: float | None = None,
) -> dict[str, Any]:
    """Sample CMEMS Chl-a monitoring (L4→L3) + Med BGC forecast at sea-biased points."""
    settings = get_settings()
    timeout = settings.connector_timeout_seconds
    west, south, east, north = (float(x) for x in bbox[:4])
    if lon is None:
        lon = (west + east) / 2.0
    if lat is None:
        lat = (south + north) / 2.0

    points = _sea_biased_points(west, south, east, north, float(lon), float(lat))
    errors: list[str] = []
    ym_list = _ym_candidates()

    monitoring = await _sample_monitoring(points, ym_list, timeout=timeout, errors=errors)
    forecast = await _sample_forecast(points, ym_list, timeout=timeout, errors=errors)

    chl_obs = monitoring.get("chl_a_mg_m3")
    chl_fc = forecast.get("chl_a_mg_m3")
    delta = None
    if chl_obs is not None and chl_fc is not None:
        delta = round(float(chl_fc) - float(chl_obs), 4)

    out = {
        "source": "cmems",
        "product": "chl_a_ufficiale_cmems",
        "tipo": "ufficiale",
        "label": "CMEMS Chl-a Med (Ocean Colour + Med MFC BGC forecast)",
        "endpoint": _WMTS,
        "license": "Generated using E.U. Copernicus Marine Service Information",
        "unit": "mg_m-3",
        "chl_a_mg_m3": chl_obs,
        "chl_a_forecast_mg_m3": chl_fc,
        "chl_a_delta_fc_minus_obs": delta,
        "monitoring": monitoring,
        "forecast": forecast,
        "sample_points_tried": [
            {"lon": round(p[0], 5), "lat": round(p[1], 5)} for p in points
        ],
        "partial_layer_errors": errors,
        "note": (
            "Monitoraggio: Ocean Colour MED L4 gap-free (fallback L3). "
            "Predittivo: Med MFC BGC analysis/forecast chl. "
            "Incrocio meteo/onde in fusion."
        ),
    }
    log.info(
        "cmems_chl_ok",
        extra={"obs": chl_obs, "fc": chl_fc, "errors": len(errors)},
    )
    return out


async def _sample_monitoring(
    points: list[tuple[float, float]],
    ym_list: list[str],
    *,
    timeout: float,
    errors: list[str],
) -> dict[str, Any]:
    # Prefer L4 gap-free; fallback L3 multi. Default TIME first (server latest).
    times: list[str | None] = [None]
    for day_back in (2, 4, 6):
        times.append((date.today() - timedelta(days=day_back)).isoformat() + "T00:00:00Z")
    for level, tmpl, product in (
        ("L4", _L4_TMPL, "chl_a_ufficiale_cmems_oc_l4"),
        ("L3", _L3_TMPL, "chl_a_ufficiale_cmems_oc_l3"),
    ):
        for ym in ym_list[:2]:
            layer = tmpl.format(ym=ym)
            for t in times:
                hit = await _try_points(
                    layer,
                    points,
                    time=t,
                    elevation=None,
                    timeout=timeout,
                    errors=errors,
                )
                if hit:
                    return {
                        "product": product,
                        "tipo": "ufficiale",
                        "level": level,
                        "layer": layer,
                        "time": t,
                        "chl_a_mg_m3": hit["value"],
                        "units": hit.get("units") or "mg m-3",
                        "lon": hit.get("lon"),
                        "lat": hit.get("lat"),
                        "dataset_id": hit.get("dataset_id"),
                    }
    errors.append("ocean_colour:nessun_campione")
    return {
        "product": "chl_a_ufficiale_cmems_oc_l4",
        "tipo": "ufficiale",
        "chl_a_mg_m3": None,
        "note": "nessun campione Ocean Colour valido sull'AOI",
    }


async def _sample_forecast(
    points: list[tuple[float, float]],
    ym_list: list[str],
    *,
    timeout: float,
    errors: list[str],
) -> dict[str, Any]:
    times: list[str | None] = [None]
    for d in (1, 2, 0):
        times.append((date.today() + timedelta(days=d)).isoformat() + "T00:00:00Z")
    for ym in ym_list[:2]:
        layer = _FC_TMPL.format(ym=ym)
        for t in times:
            hit = await _try_points(
                layer,
                points,
                time=t,
                elevation=_FC_ELEVATION,
                timeout=timeout,
                errors=errors,
            )
            if hit:
                return {
                    "product": "chl_a_ufficiale_cmems_med_bgc_forecast",
                    "tipo": "ufficiale",
                    "layer": layer,
                    "time": t,
                    "elevation": _FC_ELEVATION,
                    "chl_a_mg_m3": hit["value"],
                    "units": hit.get("units") or "mg m-3",
                    "lon": hit.get("lon"),
                    "lat": hit.get("lat"),
                    "dataset_id": hit.get("dataset_id"),
                    "horizon": "Med MFC BGC ~10-day forecast / analysis",
                }
    errors.append("med_bgc_forecast:nessun_campione")
    return {
        "product": "chl_a_ufficiale_cmems_med_bgc_forecast",
        "tipo": "ufficiale",
        "chl_a_mg_m3": None,
        "note": "nessun campione Med BGC forecast valido sull'AOI",
    }


async def _try_points(
    layer: str,
    points: list[tuple[float, float]],
    *,
    time: str | None,
    elevation: str | None,
    timeout: float,
    errors: list[str],
) -> dict[str, Any] | None:
    # Missed tiles / out-of-window TIME are expected; only unexpected errors are kept.
    for lon, lat in points:
        try:
            hit = await _get_feature_info(
                layer, lon, lat, time=time, elevation=elevation, timeout=timeout
            )
            if hit and hit.get("value") is not None:
                return hit
        except Exception as exc:
            name = type(exc).__name__
            # HTTP 4xx from WMTS = no value at cell/time — not a connector fault
            if name in {"HTTPStatusError", "ValueError"}:
                continue
            key = f"{layer.split('/')[-1]}:{name}"
            if key not in errors and len(errors) < 8:
                errors.append(key)
            log.warning("cmems_gfi_failed err=%s", name)
    return None


async def _get_feature_info(
    layer: str,
    lon: float,
    lat: float,
    *,
    time: str | None,
    elevation: str | None,
    timeout: float,
) -> dict[str, Any] | None:
    col, row, i, j = _lonlat_to_mercator_tile(lon, lat, _TILE_Z)
    params: list[tuple[str, str]] = [
        ("service", "WMTS"),
        ("request", "GetFeatureInfo"),
        ("version", "1.0.0"),
        ("layer", layer),
        ("tilematrixset", "EPSG:3857"),
        ("tilematrix", str(_TILE_Z)),
        ("tilerow", str(row)),
        ("tilecol", str(col)),
        ("i", str(i)),
        ("j", str(j)),
        ("infoformat", "application/json"),
    ]
    if time:
        params.append(("time", time))
    if elevation is not None:
        params.append(("elevation", elevation))
    url = f"{_WMTS}?{urlencode(params)}"
    data = await safe_get_json(url, timeout=timeout)
    if not isinstance(data, dict):
        return None
    feats = data.get("features") or []
    if not feats:
        return None
    props = feats[0].get("properties") or {}
    raw = props.get("value")
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return {
        "value": round(value, 4),
        "units": props.get("units"),
        "lon": props.get("lon"),
        "lat": props.get("lat"),
        "dataset_id": props.get("datasetId"),
        "variable_id": props.get("variableId"),
    }


def _lonlat_to_mercator_tile(lon: float, lat: float, z: int) -> tuple[int, int, int, int]:
    lat = max(min(lat, 85.05112878), -85.05112878)
    n = 2**z
    x = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    y = (1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * n
    return int(x), int(y), int((x - int(x)) * 256), int((y - int(y)) * 256)


def _ym_candidates() -> list[str]:
    today = date.today()
    y, m = today.year, today.month
    out: list[str] = []
    for _ in range(3):
        out.append(f"{y:04d}{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return out


def _sea_biased_points(
    west: float,
    south: float,
    east: float,
    north: float,
    lon: float,
    lat: float,
) -> list[tuple[float, float]]:
    """Centroid + coastal/offshore bias (SE for Ionio / Nardo)."""
    pts = [
        (lon, lat),
        ((west + east) / 2.0, south + (north - south) * 0.15),
        (east - (east - west) * 0.1, south + (north - south) * 0.2),
        (east - (east - west) * 0.05, (south + north) / 2.0),
        ((west + east) / 2.0, (south + north) / 2.0),
    ]
    # Dedup rounded
    seen: set[tuple[float, float]] = set()
    out: list[tuple[float, float]] = []
    for p in pts:
        key = (round(p[0], 4), round(p[1], 4))
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def offline_cmems_chl_stub(*, lon: float, lat: float) -> dict[str, Any]:
    return {
        "source": "cmems-offline",
        "product": "chl_a_ufficiale_cmems",
        "tipo": "ufficiale",
        "label": "CMEMS Chl-a (offline stub)",
        "unit": "mg_m-3",
        "chl_a_mg_m3": 0.35,
        "chl_a_forecast_mg_m3": 0.28,
        "chl_a_delta_fc_minus_obs": -0.07,
        "monitoring": {
            "product": "chl_a_ufficiale_cmems_oc_l4",
            "tipo": "ufficiale",
            "level": "L4",
            "chl_a_mg_m3": 0.35,
        },
        "forecast": {
            "product": "chl_a_ufficiale_cmems_med_bgc_forecast",
            "tipo": "ufficiale",
            "chl_a_mg_m3": 0.28,
        },
        "note": "offline fallback — nessun CMEMS live",
        "aoi_hint": {"lon": lon, "lat": lat},
        "generated_at": datetime.now(UTC).isoformat(),
    }
