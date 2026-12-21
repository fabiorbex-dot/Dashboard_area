"""Spostamento del terreno: EGMS (monitoraggio) × pioggia ERA5 / forecast (predittivo).

EGMS = prodotto ufficiale CLMS (InSAR). In questa fase l'accesso live all'Archive
API richiede token CLMS/EU Login; il connettore usa CSV EGMS caricato in Storage
(stesso prodotto ufficiale, canale upload).

La predittivita' nasce dall'incrocio: velocita' negative EGMS × pioggia recente
ERA5 (Open-Meteo) × forecast Open-Meteo (+ umidita' suolo ERA5-Land), come da
README (SAR/spostamento + forti piogge).
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any

from app.core.config import get_settings
from app.core.logging_utils import get_logger
from storage_client.safe_fs import safe_resolve

log = get_logger("dac.connectors.egms")

_MAX_HOTSPOTS = 40


def summarize_egms_csv(
    data: bytes,
    *,
    bbox: list[float],
    max_rows: int = 200_000,
) -> dict[str, Any]:
    """Parse EGMS-like CSV (lat, lon, mean_velocity[, …]) clipped to bbox."""
    text = data.decode("utf-8", errors="strict")
    if "\x00" in text[:4096]:
        raise ValueError("binary content not allowed")
    sample = text.splitlines()[:1]
    sep = ";" if sample and ";" in sample[0] and sample[0].count(";") >= sample[0].count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=sep)
    if not reader.fieldnames:
        raise ValueError("missing CSV header")
    fields = {h.strip().lower(): h for h in reader.fieldnames}
    lat_k = _pick(fields, "latitude", "lat", "lat_wgs84")
    lon_k = _pick(fields, "longitude", "lon", "long", "lon_wgs84")
    vel_k = _pick(
        fields,
        "mean_velocity",
        "velocity",
        "vel",
        "mean_velo",
        "vel_v",
        "vertical_velocity",
    )
    if not lat_k or not lon_k or not vel_k:
        raise ValueError("columns required: latitude, longitude, mean_velocity")

    min_lon, min_lat, max_lon, max_lat = (float(x) for x in bbox[:4])
    points: list[dict[str, float]] = []
    for i, row in enumerate(reader):
        if i >= max_rows:
            break
        try:
            lat = float(row[lat_k])
            lon = float(row[lon_k])
            vel = float(row[vel_k])
        except (KeyError, TypeError, ValueError):
            continue
        if min_lon <= lon <= max_lon and min_lat <= lat <= max_lat:
            points.append({"lon": lon, "lat": lat, "velocity_mm_y": vel})

    if not points:
        return {
            "source": "egms-csv",
            "product": "egms_ufficiale_clms_upload",
            "tipo": "ufficiale",
            "points": 0,
            "mean_velocity_mm_y": None,
            "min_velocity_mm_y": None,
            "max_velocity_mm_y": None,
            "subsidence_share": None,
            "hotspots": [],
            "label": "EGMS (nessun punto in bbox)",
        }

    velocities = [p["velocity_mm_y"] for p in points]
    mean_v = sum(velocities) / len(velocities)
    sub = sum(1 for v in velocities if v < -2.0) / len(velocities)
    # Hotspots: strongest negative velocities
    hot = sorted(points, key=lambda p: p["velocity_mm_y"])[:_MAX_HOTSPOTS]
    hot = [h for h in hot if h["velocity_mm_y"] <= -2.0][:_MAX_HOTSPOTS]
    out = {
        "source": "egms-csv",
        "product": "egms_ufficiale_clms_upload",
        "tipo": "ufficiale",
        "label": "EGMS CLMS — spostamento terreno (upload prodotto ufficiale)",
        "points": len(velocities),
        "mean_velocity_mm_y": round(mean_v, 3),
        "min_velocity_mm_y": round(min(velocities), 3),
        "max_velocity_mm_y": round(max(velocities), 3),
        "subsidence_share": round(sub, 3),
        "hotspots": [
            {
                "lon": round(h["lon"], 6),
                "lat": round(h["lat"], 6),
                "velocity_mm_y": round(h["velocity_mm_y"], 3),
            }
            for h in hot
        ],
        "note": (
            "Prodotto EGMS ufficiale via CSV upload (Archive API live richiede auth CLMS). "
            "Monitoraggio velocita' InSAR; predittivita' via correlazione pioggia."
        ),
    }
    log.info("egms_ok", extra={"points": len(velocities), "hotspots": len(hot)})
    return out


def correlate_ground_motion(
    egms: dict[str, Any] | None,
    hydro: dict[str, Any] | None,
    *,
    forecast_rain_mm: float | None = None,
    forecast_rain_7d_mm: float | None = None,
) -> dict[str, Any]:
    """Incrocio monitoraggio EGMS × idrologia ERA5/forecast → pacchetto spostamento."""
    egms = egms or {}
    hydro = hydro or {}
    rain = hydro.get("rain") if isinstance(hydro.get("rain"), dict) else {}
    soil = hydro.get("soil_moisture") if isinstance(hydro.get("soil_moisture"), dict) else {}

    mean_v = egms.get("mean_velocity_mm_y")
    min_v = egms.get("min_velocity_mm_y")
    hotspots = list(egms.get("hotspots") or [])
    recent7 = rain.get("recent_7d_mm")
    recent30 = rain.get("recent_30d_mm")
    max_day = rain.get("max_day_mm")
    soil_recent = soil.get("recent_7d_mean")

    subsidence = mean_v is not None and float(mean_v) <= -2.0
    strong_sub = (min_v is not None and float(min_v) <= -8.0) or (
        mean_v is not None and float(mean_v) <= -5.0
    )
    wet_recent = recent7 is not None and float(recent7) >= 25.0
    wet_month = recent30 is not None and float(recent30) >= 80.0
    extreme_day = max_day is not None and float(max_day) >= 40.0
    wet_forecast = (forecast_rain_mm is not None and float(forecast_rain_mm) >= 15.0) or (
        forecast_rain_7d_mm is not None and float(forecast_rain_7d_mm) >= 40.0
    )
    soil_wet = soil_recent is not None and float(soil_recent) >= 0.35

    # Monitoring signal: EGMS alone
    monitoring_active = bool(subsidence or hotspots)
    # Predictive: unstable ground × hydro load (recent and/or forecast)
    hydro_load = wet_recent or wet_month or extreme_day or wet_forecast or soil_wet
    predictive_active = bool(monitoring_active and hydro_load)

    severity = 0
    if monitoring_active:
        severity = 1
    if strong_sub:
        severity = 2
    if predictive_active:
        severity = max(severity, 3)
    if predictive_active and strong_sub and (wet_forecast or extreme_day):
        severity = 4

    out = {
        "product": "ground_motion_egms_x_rain",
        "label": "Spostamento terreno — EGMS × pioggia ERA5/Open-Meteo",
        "monitoring": {
            "active": monitoring_active,
            "egms_mean_mm_y": mean_v,
            "egms_min_mm_y": min_v,
            "hotspots_n": len(hotspots),
            "fonte_egms": egms.get("source") or "n/d",
            "tipo_egms": egms.get("tipo") or "proxy",
        },
        "predictive": {
            "active": predictive_active,
            "hydro_load": hydro_load,
            "rain_recent_7d_mm": recent7,
            "rain_recent_30d_mm": recent30,
            "rain_max_day_mm": max_day,
            "forecast_rain_mm": forecast_rain_mm,
            "forecast_rain_7d_mm": forecast_rain_7d_mm,
            "soil_moisture_7d": soil_recent,
            "drivers": _drivers(
                wet_recent=wet_recent,
                wet_month=wet_month,
                extreme_day=extreme_day,
                wet_forecast=wet_forecast,
                soil_wet=soil_wet,
                strong_sub=strong_sub,
            ),
        },
        "severity": severity,
        "hotspots": hotspots[:12],
        "note": (
            "Screening: velocita' EGMS (monitoraggio) incrociata con carico idrico "
            "ERA5/ERA5-Land + forecast. Non sostituisce perizie geotecnica."
        ),
    }
    return out


async def fetch_egms_from_storage(object_key: str, bbox: list[float]) -> dict[str, Any]:
    settings = get_settings()
    path = safe_resolve(settings.storage_root, object_key)
    if not path.is_file():
        raise ValueError("egms object not found")
    if path.suffix.lower() not in {".csv", ".txt"}:
        raise ValueError("egms connector supports CSV/TXT in this phase")
    size = path.stat().st_size
    if size > settings.max_upload_bytes:
        raise ValueError("egms file too large")
    data = path.read_bytes()
    return summarize_egms_csv(data, bbox=bbox)


def offline_egms_stub(*, lon: float, lat: float) -> dict[str, Any]:
    return {
        "source": "egms-offline",
        "product": "egms_ufficiale_clms_upload",
        "tipo": "ufficiale",
        "label": "EGMS (offline stub)",
        "points": 3,
        "mean_velocity_mm_y": -3.5,
        "min_velocity_mm_y": -6.2,
        "max_velocity_mm_y": -1.1,
        "subsidence_share": 0.67,
        "hotspots": [
            {"lon": lon, "lat": lat, "velocity_mm_y": -6.2},
            {"lon": lon + 0.01, "lat": lat - 0.005, "velocity_mm_y": -4.1},
        ],
        "note": "offline fallback — CSV EGMS non caricato",
        "generated_at": datetime.now(UTC).isoformat(),
    }


def _drivers(
    *,
    wet_recent: bool,
    wet_month: bool,
    extreme_day: bool,
    wet_forecast: bool,
    soil_wet: bool,
    strong_sub: bool,
) -> list[str]:
    out: list[str] = []
    if strong_sub:
        out.append("subsidenza_EGMS_forte")
    if wet_recent:
        out.append("pioggia_ERA5_7g")
    if wet_month:
        out.append("pioggia_ERA5_30g")
    if extreme_day:
        out.append("evento_pioggia_estremo")
    if wet_forecast:
        out.append("forecast_pioggia")
    if soil_wet:
        out.append("suolo_umido_ERA5-Land")
    return out


def _pick(fields: dict[str, str], *names: str) -> str | None:
    for n in names:
        if n in fields:
            return fields[n]
    for key, original in fields.items():
        for n in names:
            if n in key:
                return original
    return None
