"""Pioggia ERA5 + umidità suolo ERA5-Land via Open-Meteo archive.

Nota onesta sulla provenienza:
- precipitazione: modello **ERA5** (Copernicus/ECMWF) esposto da Open-Meteo;
  ERA5-Land su Open-Meteo **non** espone precipitation_sum (forcing field).
- soil moisture: **ERA5-Land** orario → media giornaliera (variabile land-surface).

Usato per correlare spostamento terreno EGMS × carico idrico (README: SAR + forti piogge).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from app.core.config import get_settings
from app.core.http_client import safe_get_json
from app.core.logging_utils import get_logger

log = get_logger("dac.connectors.era5_hydro")

_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"


async def fetch_era5_hydro_history(
    lon: float,
    lat: float,
    *,
    days: int | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    n = days or max(settings.connector_history_days, 90)
    n = max(30, min(n, 366))
    # ERA5 archive lag ~5 days
    end = datetime.now(UTC).date() - timedelta(days=6)
    start = end - timedelta(days=n - 1)

    rain = await _fetch_era5_precip(lon, lat, start, end, timeout=settings.connector_timeout_seconds)
    soil = await _fetch_era5_land_soil(
        lon, lat, start, end, timeout=settings.connector_timeout_seconds
    )

    rain_vals = [float(x) for x in (rain.get("precipitation_sum") or []) if x is not None]
    soil_daily = soil.get("soil_moisture_daily_mean") or []

    recent7 = rain_vals[-7:] if rain_vals else []
    recent30 = rain_vals[-30:] if rain_vals else []
    out = {
        "source": "open-meteo/era5+era5_land",
        "product": "rain_era5_proxy_open_meteo",
        "tipo": "proxy",
        "label": "ERA5 precip + ERA5-Land soil moisture (via Open-Meteo)",
        "lon": lon,
        "lat": lat,
        "days": n,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "rain": {
            "fonte": "ERA5 via Open-Meteo archive (models=era5)",
            "unit": "mm",
            "sum_mm": round(sum(rain_vals), 1) if rain_vals else None,
            "max_day_mm": round(max(rain_vals), 2) if rain_vals else None,
            "mean_day_mm": round(sum(rain_vals) / len(rain_vals), 2) if rain_vals else None,
            "wet_days_ge_10mm": sum(1 for v in rain_vals if v >= 10.0),
            "recent_7d_mm": round(sum(recent7), 1) if recent7 else None,
            "recent_30d_mm": round(sum(recent30), 1) if recent30 else None,
        },
        "soil_moisture": {
            "fonte": "ERA5-Land via Open-Meteo archive (hourly→daily mean)",
            "unit": "m3_m-3",
            "mean": _avg(soil_daily),
            "max": round(max(soil_daily), 4) if soil_daily else None,
            "recent_7d_mean": _avg(soil_daily[-7:]) if soil_daily else None,
        },
        "note": (
            "Precipitazione da ERA5 (non ERA5-Land: OM non espone precip land). "
            "Umidità suolo da ERA5-Land. Canale di accesso: Open-Meteo."
        ),
    }
    log.info(
        "era5_hydro_ok",
        extra={"rain_sum": (out["rain"] or {}).get("sum_mm"), "days": n},
    )
    return out


async def _fetch_era5_precip(
    lon: float, lat: float, start: date, end: date, *, timeout: float
) -> dict[str, Any]:
    query = urlencode(
        {
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "daily": "precipitation_sum",
            "models": "era5",
            "timezone": "Europe/Rome",
        }
    )
    data = await safe_get_json(f"{_ARCHIVE}?{query}", timeout=timeout)
    if not isinstance(data, dict):
        raise ValueError("era5 precip payload invalid")
    return data.get("daily") or {}


async def _fetch_era5_land_soil(
    lon: float, lat: float, start: date, end: date, *, timeout: float
) -> dict[str, Any]:
    # Hourly soil moisture (daily var not always exposed for era5_land on OM)
    query = urlencode(
        {
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "hourly": "soil_moisture_0_to_7cm",
            "models": "era5_land",
            "timezone": "Europe/Rome",
        }
    )
    try:
        data = await safe_get_json(f"{_ARCHIVE}?{query}", timeout=timeout)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    hourly = data.get("hourly") or {}
    times = hourly.get("time") or []
    vals = hourly.get("soil_moisture_0_to_7cm") or []
    by_day: dict[str, list[float]] = {}
    for t, v in zip(times, vals, strict=False):
        if v is None or not t:
            continue
        day = str(t)[:10]
        by_day.setdefault(day, []).append(float(v))
    daily_mean = [
        sum(xs) / len(xs) for day in sorted(by_day) for xs in [by_day[day]] if xs
    ]
    return {"soil_moisture_daily_mean": daily_mean}


def _avg(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 4) if xs else None


def offline_era5_hydro_stub(*, lon: float, lat: float) -> dict[str, Any]:
    return {
        "source": "open-meteo/era5-offline",
        "product": "rain_era5_proxy_open_meteo",
        "tipo": "proxy",
        "label": "ERA5 hydro (offline stub)",
        "lon": lon,
        "lat": lat,
        "days": 90,
        "rain": {
            "fonte": "offline",
            "unit": "mm",
            "sum_mm": 120.0,
            "max_day_mm": 28.0,
            "mean_day_mm": 1.3,
            "wet_days_ge_10mm": 4,
            "recent_7d_mm": 18.0,
            "recent_30d_mm": 45.0,
        },
        "soil_moisture": {
            "fonte": "offline",
            "unit": "m3_m-3",
            "mean": 0.28,
            "max": 0.35,
            "recent_7d_mean": 0.30,
        },
        "note": "offline fallback",
        "generated_at": datetime.now(UTC).isoformat(),
    }
