"""Deflusso e accumuli d'acqua — monitoraggio DEM (TWI/HAND/flow/depressioni) × SCS-CN.

Monitoraggio: morfologia da griglia DEM (COP30 preview o Tinitaly analysis-ready)
  - TWI (topographic wetness)
  - HAND (height above nearest drainage)
  - flow accumulation D8
  - depressioni chiuse (priority-flood)
  - NDWI S2 opzionale come corroborazione ottica (README)

Predittivo: SCS Curve Number con:
  - pioggia forecast Open-Meteo
  - AMC da ERA5 precip + umidità suolo ERA5-Land (via Open-Meteo)

Screening proxy — non modello idraulico certificato / non sostituisce PAI.
"""

from __future__ import annotations

from typing import Any

from app.core.logging_utils import get_logger

log = get_logger("dac.connectors.runoff")

# CN base screening per mosaico agricolo/urbano costiero mediterraneo (proxy)
_CN_BASE = 72.0


def build_water_runoff_pack(
    dem: dict[str, Any] | None,
    era5_hydro: dict[str, Any] | None,
    *,
    forecast_rain_mm: float | None = None,
    forecast_rain_7d_mm: float | None = None,
    ndwi: float | None = None,
    thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Assemble monitoring × predictive correlate pack from context inputs."""
    th = thresholds or {}
    mon = _monitoring_from_dem(dem, ndwi=ndwi, thresholds=th)
    pred = scs_cn_predictive(
        era5_hydro,
        forecast_rain_mm=forecast_rain_mm,
        forecast_rain_7d_mm=forecast_rain_7d_mm,
        thresholds=th,
    )
    corr = correlate_water_runoff(mon, pred, thresholds=th)
    dem = dem or {}
    tinitaly = dem.get("tinitaly") if isinstance(dem.get("tinitaly"), dict) else {}
    dem_tipo = (
        "ufficiale"
        if tinitaly.get("analysis_ready")
        else "preview"
    )
    out = {
        "source": dem.get("source") or "dem+era5+open-meteo",
        "product": "water_runoff_proxy_dem_scs_cn",
        "tipo": "proxy",
        "label": "Deflusso e accumuli — TWI/HAND/flow/depressioni × SCS-CN",
        "dem_tipo": dem_tipo,
        "monitoring": mon,
        "predictive": pred,
        "correlation": corr,
        "note": (
            "Monitoraggio morfologico DEM + predittivo SCS-CN (ERA5/ERA5-Land + "
            "forecast Open-Meteo). Screening; non modello idraulico ufficiale."
        ),
    }
    log.info(
        "runoff_ok",
        extra={
            "pits": (mon.get("closed_depressions") or {}).get("count"),
            "twi_max": (mon.get("twi") or {}).get("max"),
            "q_mm": pred.get("runoff_mm"),
            "sev": corr.get("severity"),
        },
    )
    return out


def correlate_water_runoff(
    monitoring: dict[str, Any] | None,
    predictive: dict[str, Any] | None,
    *,
    thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    th = thresholds or {}
    mon = monitoring or {}
    pred = predictive or {}

    twi_high = float(th.get("twi_high", 8.0))
    hand_low = float(th.get("hand_low_m", 2.0))
    runoff_media = float(th.get("scs_runoff_media_mm", 10.0))
    runoff_alta = float(th.get("scs_runoff_alta_mm", 25.0))
    pit_media = float(th.get("pit_media_m", 2.0))

    twi = mon.get("twi") if isinstance(mon.get("twi"), dict) else {}
    hand = mon.get("hand") if isinstance(mon.get("hand"), dict) else {}
    flow = mon.get("flow_accumulation") if isinstance(mon.get("flow_accumulation"), dict) else {}
    pits = mon.get("closed_depressions") if isinstance(mon.get("closed_depressions"), dict) else {}

    twi_hit = twi.get("max") is not None and float(twi["max"]) >= twi_high
    hand_hit = hand.get("min_m") is not None and float(hand["min_m"]) <= hand_low
    pit_hit = (
        (pits.get("max_depth_m") is not None and float(pits["max_depth_m"]) >= pit_media)
        or int(pits.get("count") or 0) >= 1
    )
    flow_hit = int(flow.get("stream_cells") or 0) >= 5
    ndwi_hit = mon.get("ndwi_wet") is True

    monitoring_active = bool(twi_hit or hand_hit or pit_hit or flow_hit or ndwi_hit)

    q = pred.get("runoff_mm")
    q_hit = q is not None and float(q) >= runoff_media
    q_high = q is not None and float(q) >= runoff_alta
    rain_fc = pred.get("forecast_rain_mm")
    rain_hit = rain_fc is not None and float(rain_fc) >= float(th.get("rain_flood_mm", 15.0))
    predictive_active = bool(q_hit or rain_hit or pred.get("amc") == "III")

    combined = monitoring_active and predictive_active

    severity = 0
    if monitoring_active:
        severity = 1
    if predictive_active:
        severity = max(severity, 2)
    if combined:
        severity = 3
    if combined and (q_high or (pit_hit and q_hit)):
        severity = 4

    drivers: list[str] = []
    if twi_hit:
        drivers.append("TWI_alto")
    if hand_hit:
        drivers.append("HAND_basso")
    if pit_hit:
        drivers.append("depressioni_chiuse")
    if flow_hit:
        drivers.append("flow_accumulation")
    if ndwi_hit:
        drivers.append("NDWI_umido")
    if q_hit:
        drivers.append("SCS_CN_deflusso")
    if rain_hit:
        drivers.append("forecast_pioggia")
    if pred.get("amc") == "III":
        drivers.append("AMC_umido_ERA5")

    return {
        "monitoring_active": monitoring_active,
        "predictive_active": predictive_active,
        "combined": combined,
        "severity": severity,
        "drivers": drivers,
        "note": "Screening deflusso/accumuli; non sostituisce studi idraulici",
    }


def scs_cn_predictive(
    era5_hydro: dict[str, Any] | None,
    *,
    forecast_rain_mm: float | None = None,
    forecast_rain_7d_mm: float | None = None,
    cn_base: float = _CN_BASE,
    thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    """SCS-CN runoff depth (mm) from forecast rain + AMC from ERA5/ERA5-Land."""
    th = thresholds or {}
    hydro = era5_hydro or {}
    rain = hydro.get("rain") if isinstance(hydro.get("rain"), dict) else {}
    soil = hydro.get("soil_moisture") if isinstance(hydro.get("soil_moisture"), dict) else {}

    recent7 = rain.get("recent_7d_mm")
    soil7 = soil.get("recent_7d_mean")
    amc = _amc_from_antecedent(
        recent7_mm=float(recent7) if recent7 is not None else None,
        soil_mean=float(soil7) if soil7 is not None else None,
        soil_wet=float(th.get("egms_soil_wet", 0.35)),
    )
    cn = _cn_for_amc(cn_base, amc)
    # Event rain: prefer 7d forecast sum, else day rain
    p = None
    if forecast_rain_7d_mm is not None:
        p = float(forecast_rain_7d_mm)
    elif forecast_rain_mm is not None:
        p = float(forecast_rain_mm)
    q = scs_runoff_mm(p, cn) if p is not None else None
    q_day = (
        scs_runoff_mm(float(forecast_rain_mm), cn)
        if forecast_rain_mm is not None
        else None
    )

    return {
        "product": "runoff_proxy_scs_cn_era5_open_meteo",
        "tipo": "proxy",
        "method": "SCS-CN",
        "fonte": "ERA5 precip + ERA5-Land soil (AMC) × Open-Meteo forecast rain",
        "cn_base": cn_base,
        "cn_adjusted": round(cn, 1),
        "amc": amc,
        "forecast_rain_mm": round(float(forecast_rain_mm), 1)
        if forecast_rain_mm is not None
        else None,
        "forecast_rain_7d_mm": round(float(forecast_rain_7d_mm), 1)
        if forecast_rain_7d_mm is not None
        else None,
        "antecedent_rain_7d_mm": round(float(recent7), 1) if recent7 is not None else None,
        "soil_moisture_7d": round(float(soil7), 4) if soil7 is not None else None,
        "runoff_mm": q,
        "runoff_day_mm": q_day,
        "note": (
            "CN proxy senza carta uso suolo; AMC da ERA5/ERA5-Land. "
            "Q = (P-Ia)²/(P-Ia+S), Ia=0.2S"
        ),
    }


def scs_runoff_mm(precip_mm: float, cn: float) -> float:
    """NRCS SCS-CN direct runoff depth (mm)."""
    cn = min(98.0, max(30.0, float(cn)))
    p = max(0.0, float(precip_mm))
    s = (25400.0 / cn) - 254.0
    ia = 0.2 * s
    if p <= ia:
        return 0.0
    q = (p - ia) ** 2 / (p - ia + s)
    return round(q, 2)


def _cn_for_amc(cn2: float, amc: str) -> float:
    """Convert AMC II CN to AMC I / III (USDA SCS)."""
    cn2 = min(98.0, max(30.0, float(cn2)))
    if amc == "I":
        return cn2 / (2.281 - 0.01281 * cn2)
    if amc == "III":
        return cn2 / (0.427 + 0.00573 * cn2)
    return cn2


def _amc_from_antecedent(
    *,
    recent7_mm: float | None,
    soil_mean: float | None,
    soil_wet: float,
) -> str:
    wet_rain = recent7_mm is not None and recent7_mm >= 53.0  # classic AMC III ~5d scaled
    dry_rain = recent7_mm is not None and recent7_mm <= 13.0
    wet_soil = soil_mean is not None and soil_mean >= soil_wet
    dry_soil = soil_mean is not None and soil_mean <= soil_wet * 0.55
    if wet_rain or wet_soil:
        return "III"
    if dry_rain and (dry_soil or soil_mean is None):
        return "I"
    return "II"


def _monitoring_from_dem(
    dem: dict[str, Any] | None,
    *,
    ndwi: float | None,
    thresholds: dict[str, float],
) -> dict[str, Any]:
    dem = dem or {}
    hydro = dem.get("hydro") if isinstance(dem.get("hydro"), dict) else {}
    pits = dem.get("dem_pits") or hydro.get("dem_pits") or []
    if not isinstance(pits, list):
        pits = []
    twi = hydro.get("twi") if isinstance(hydro.get("twi"), dict) else {}
    hand = hydro.get("hand") if isinstance(hydro.get("hand"), dict) else {}
    flow = (
        hydro.get("flow_accumulation")
        if isinstance(hydro.get("flow_accumulation"), dict)
        else {}
    )
    hotspots = hydro.get("hotspots") if isinstance(hydro.get("hotspots"), list) else []
    max_depth = max((float(p.get("depth") or 0) for p in pits), default=None)
    ndwi_wet_th = float(thresholds.get("ndwi_wet", -0.05))
    ndwi_wet = ndwi is not None and float(ndwi) > ndwi_wet_th

    # Prefer deepest pit, else highest TWI hotspot
    focus: dict[str, Any] | None = None
    if pits:
        focus = max(pits, key=lambda p: float(p.get("depth") or 0) * max(float(p.get("ha") or 0.001), 0.001))
    elif hotspots:
        focus = hotspots[0]

    flow_lines = dem.get("flow_lines") or hydro.get("flow_lines") or []
    if not isinstance(flow_lines, list):
        flow_lines = []
    contours = dem.get("contours") or hydro.get("contours") or []
    if not isinstance(contours, list):
        contours = []
    return {
        "product": "terrain_hydro_proxy_dem",
        "tipo": "preview",
        "fonte": dem.get("source") or "COP DEM / Tinitaly",
        "twi": twi,
        "hand": hand,
        "flow_accumulation": {
            **flow,
            "stream_cells": flow.get("stream_cells", dem.get("flow_cells") or hydro.get("flow_cells") or 0),
        },
        "flow_lines": flow_lines[:160],
        "contours": contours[:80],
        "hydro_overlay_png": dem.get("hydro_overlay_png") or hydro.get("hydro_overlay_png"),
        "hydro_overlay_bounds": dem.get("hydro_overlay_bounds")
        or hydro.get("hydro_overlay_bounds"),
        "closed_depressions": {
            "count": len(pits),
            "max_depth_m": round(max_depth, 2) if max_depth is not None else None,
            "pits": pits[:40],
        },
        "ndwi": ndwi,
        "ndwi_wet": ndwi_wet,
        "hotspots": hotspots[:8],
        "focus": focus,
        "note": "TWI/HAND/flow/depressioni/isoipse da griglia DEM; NDWI S2 opzionale",
    }


def offline_water_runoff_stub(*, lon: float, lat: float) -> dict[str, Any]:
    dem = {
        "source": "offline",
        "dem_pits": [
            {"lon": lon, "lat": lat, "depth": 2.5, "ha": 0.4, "catchHa": 12.0, "z": 40.0}
        ],
        "flow_cells": 14,
        "hydro": {
            "dem_pits": [
                {"lon": lon, "lat": lat, "depth": 2.5, "ha": 0.4, "catchHa": 12.0, "z": 40.0}
            ],
            "flow_cells": 14,
            "twi": {"max": 9.5, "p90": 8.2, "mean": 5.1},
            "hand": {"min_m": 0.8, "p10_m": 1.2, "mean_m": 4.5},
            "flow_accumulation": {
                "max_cells": 420.0,
                "p90_cells": 180.0,
                "stream_cells": 14,
                "threshold_cells": 200.0,
            },
            "flow_lines": [
                [[lon - 0.01, lat + 0.008], [lon - 0.004, lat + 0.003], [lon, lat]],
                [[lon + 0.008, lat + 0.006], [lon + 0.003, lat + 0.002], [lon, lat]],
            ],
            "hotspots": [
                {"lon": lon, "lat": lat, "twi": 9.5, "hand_m": 0.8, "flow_acc": 220.0, "z": 40.0}
            ],
        },
        "flow_lines": [
            [[lon - 0.01, lat + 0.008], [lon - 0.004, lat + 0.003], [lon, lat]],
            [[lon + 0.008, lat + 0.006], [lon + 0.003, lat + 0.002], [lon, lat]],
        ],
        "tinitaly": None,
    }
    hydro = {
        "rain": {"recent_7d_mm": 40.0, "recent_30d_mm": 90.0},
        "soil_moisture": {"recent_7d_mean": 0.38},
    }
    return build_water_runoff_pack(
        dem,
        hydro,
        forecast_rain_mm=22.0,
        forecast_rain_7d_mm=45.0,
        ndwi=0.05,
    )
