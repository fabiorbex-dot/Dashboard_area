"""KBDI + Fosberg (FFWI / mFFWI) da Open-Meteo / ERA5 — predittivo incendio.

Indici scientifici classici (Keetch-Byram 1968; Fosberg 1978; Goodrick mFFWI):
- KBDI: siccita' combustibile da Tmax + precipitazione (ERA5 daily via OM)
- FFWI: potenziale meteo fine-fuel da T, RH, vento (forecast/archive orario)
- mFFWI: FFWI × FAF(KBDI) — include memoria di siccita'

NON sono FWI EFFIS/CEMS. Etichetta: screening/proxy derivato.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from app.core.config import get_settings
from app.core.http_client import safe_get_json
from app.core.logging_utils import get_logger

log = get_logger("dac.connectors.fire_weather")

_FORECAST = "https://api.open-meteo.com/v1/forecast"
_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"


async def fetch_fire_weather(lon: float, lat: float) -> dict[str, Any]:
    settings = get_settings()
    timeout = settings.connector_timeout_seconds
    kbdi_pack = await _compute_kbdi_era5(lon, lat, timeout=timeout)
    fosberg_pack = await _compute_fosberg_forecast(lon, lat, timeout=timeout)

    kbdi = kbdi_pack.get("kbdi")
    ffwi = fosberg_pack.get("ffwi")
    mffwi = None
    if kbdi is not None and ffwi is not None:
        faf = 0.000002 * float(kbdi) ** 2 + 0.72
        mffwi = round(float(ffwi) * faf, 2)

    danger = _danger_level(kbdi=kbdi, ffwi=ffwi, mffwi=mffwi)
    out = {
        "source": "open-meteo/era5+forecast",
        "product": "fire_weather_proxy_kbdi_fosberg",
        "tipo": "proxy",
        "label": "KBDI + Fosberg/mFFWI (ERA5/Open-Meteo) — predittivo, non FWI EFFIS",
        "lon": lon,
        "lat": lat,
        "kbdi": kbdi,
        "kbdi_meta": kbdi_pack,
        "ffwi": ffwi,
        "mffwi": mffwi,
        "fosberg_meta": fosberg_pack,
        "danger_level": danger,
        "note": (
            "KBDI da ERA5 daily (Tmax, precip); Fosberg da forecast orario. "
            "Non chiamare FWI: solo EFFIS/CEMS e' FWI ufficiale."
        ),
    }
    log.info(
        "fire_weather_ok",
        extra={"kbdi": kbdi, "ffwi": ffwi, "mffwi": mffwi, "danger": danger},
    )
    return out


async def _compute_kbdi_era5(lon: float, lat: float, *, timeout: float) -> dict[str, Any]:
    # Spin-up ~120 giorni ERA5 (lag ~5 giorni)
    end = datetime.now(UTC).date() - timedelta(days=6)
    start = end - timedelta(days=119)
    query = urlencode(
        {
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "daily": "temperature_2m_max,precipitation_sum",
            "models": "era5",
            "timezone": "Europe/Rome",
        }
    )
    data = await safe_get_json(f"{_ARCHIVE}?{query}", timeout=timeout)
    if not isinstance(data, dict):
        raise ValueError("era5 kbdi payload invalid")
    daily = data.get("daily") or {}
    tmax = daily.get("temperature_2m_max") or []
    precip = daily.get("precipitation_sum") or []
    times = daily.get("time") or []
    pairs: list[tuple[float, float]] = []
    for t, p in zip(tmax, precip, strict=False):
        if t is None or p is None:
            continue
        pairs.append((float(t), float(p)))
    if len(pairs) < 14:
        return {"kbdi": None, "fonte": "ERA5", "days": len(pairs), "note": "serie troppo corta"}

    annual_mm = sum(p for _, p in pairs) * (365.25 / len(pairs))
    kbdi = _kbdi_series(pairs, annual_precip_mm=annual_mm)
    return {
        "kbdi": round(kbdi, 1),
        "fonte": "ERA5 via Open-Meteo archive",
        "days": len(pairs),
        "annual_precip_mm_est": round(annual_mm, 1),
        "end_date": times[-1] if times else end.isoformat(),
        "tmax_c_last": pairs[-1][0],
        "precip_mm_last": pairs[-1][1],
    }


async def _compute_fosberg_forecast(lon: float, lat: float, *, timeout: float) -> dict[str, Any]:
    query = urlencode(
        {
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "hourly": "temperature_2m,relative_humidity_2m,wind_speed_10m",
            "forecast_days": "3",
            "timezone": "Europe/Rome",
            "wind_speed_unit": "ms",
        }
    )
    data = await safe_get_json(f"{_FORECAST}?{query}", timeout=timeout)
    if not isinstance(data, dict):
        raise ValueError("forecast fosberg payload invalid")
    hourly = data.get("hourly") or {}
    temps = hourly.get("temperature_2m") or []
    rhs = hourly.get("relative_humidity_2m") or []
    winds = hourly.get("wind_speed_10m") or []
    times = hourly.get("time") or []
    values: list[float] = []
    peak_i = None
    peak_v = -1.0
    for i, (t, rh, w) in enumerate(zip(temps, rhs, winds, strict=False)):
        if t is None or rh is None or w is None:
            continue
        v = fosberg_ffwi_celsius(float(t), float(rh), float(w))
        values.append(v)
        if v > peak_v:
            peak_v = v
            peak_i = i
    if not values:
        return {"ffwi": None, "fonte": "Open-Meteo forecast"}
    # Also daily-style: max T, min RH, mean wind of next 24h
    n = min(24, len(temps), len(rhs), len(winds))
    day_ffwi = None
    if n >= 6:
        t_slice = [float(x) for x in temps[:n] if x is not None]
        rh_slice = [float(x) for x in rhs[:n] if x is not None]
        w_slice = [float(x) for x in winds[:n] if x is not None]
        if t_slice and rh_slice and w_slice:
            day_ffwi = round(
                fosberg_ffwi_celsius(max(t_slice), min(rh_slice), sum(w_slice) / len(w_slice)),
                2,
            )
    return {
        "ffwi": round(peak_v, 2),
        "ffwi_next24h": day_ffwi,
        "fonte": "Open-Meteo forecast hourly",
        "peak_time": times[peak_i] if peak_i is not None and peak_i < len(times) else None,
        "hours": len(values),
    }


def fosberg_ffwi_celsius(temp_c: float, rh_pct: float, wind_ms: float) -> float:
    """Fosberg Fire Weather Index — input °C, %, m/s → convert to °F, mph."""
    t_f = temp_c * 9.0 / 5.0 + 32.0
    wind_mph = wind_ms * 2.2369362920544
    rh = max(0.0, min(100.0, rh_pct))
    m = _equilibrium_moisture(t_f, rh)
    eta = 1.0 - 2.0 * (m / 30.0) + 1.5 * (m / 30.0) ** 2 - 0.5 * (m / 30.0) ** 3
    return float(eta * math.sqrt(1.0 + wind_mph**2) / 0.3002)


def _equilibrium_moisture(t_f: float, rh: float) -> float:
    if rh < 10:
        return 0.03229 + 0.281073 * rh - 0.000578 * rh * t_f
    if rh < 50:
        return 2.22749 + 0.160107 * rh - 0.01478 * t_f
    return 21.0606 + 0.005565 * rh**2 - 0.00035 * rh * t_f - 0.483199 * rh


def _kbdi_series(
    daily_tmax_c_precip_mm: list[tuple[float, float]],
    *,
    annual_precip_mm: float,
) -> float:
    """Keetch-Byram Drought Index (0–800). Spin-up from 0 over the series."""
    annual_in = max(annual_precip_mm / 25.4, 1.0)
    kbdi = 0.0
    rain_deficit = 0.0  # inches toward 0.20" threshold
    for tmax_c, precip_mm in daily_tmax_c_precip_mm:
        t_f = tmax_c * 9.0 / 5.0 + 32.0
        rain_in = max(precip_mm, 0.0) / 25.4
        # Net rainfall after 0.20" canopy interception (with carry)
        rain_deficit += rain_in
        net = 0.0
        if rain_deficit > 0.20:
            net = rain_deficit - 0.20
            rain_deficit = 0.0
        # Drought factor (Keetch-Byram)
        exp_term = math.exp(0.0486 * t_f) * 0.968 - 8.30
        denom = 1.0 + 10.88 * math.exp(-0.0441 * annual_in)
        df = (800.0 - kbdi) * max(exp_term, 0.0) * 0.001 / denom
        kbdi = kbdi + df - 100.0 * net
        kbdi = max(0.0, min(800.0, kbdi))
    return kbdi


def _danger_level(*, kbdi: float | None, ffwi: float | None, mffwi: float | None) -> str:
    score = 0
    if kbdi is not None:
        if kbdi >= 600:
            score = max(score, 3)
        elif kbdi >= 400:
            score = max(score, 2)
        elif kbdi >= 200:
            score = max(score, 1)
    peak = mffwi if mffwi is not None else ffwi
    if peak is not None:
        if peak >= 50:
            score = max(score, 3)
        elif peak >= 30:
            score = max(score, 2)
        elif peak >= 15:
            score = max(score, 1)
    return {0: "basso", 1: "moderato", 2: "alto", 3: "molto_alto"}.get(score, "basso")


def offline_fire_weather_stub(*, lon: float, lat: float) -> dict[str, Any]:
    return {
        "source": "open-meteo/era5-offline",
        "product": "fire_weather_proxy_kbdi_fosberg",
        "tipo": "proxy",
        "label": "KBDI/Fosberg (offline stub)",
        "lon": lon,
        "lat": lat,
        "kbdi": 320.0,
        "ffwi": 22.0,
        "mffwi": 28.0,
        "danger_level": "moderato",
        "note": "offline fallback — non FWI EFFIS",
        "generated_at": datetime.now(UTC).isoformat(),
    }
