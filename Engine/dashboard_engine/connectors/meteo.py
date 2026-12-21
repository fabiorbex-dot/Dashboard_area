"""Open-Meteo forecast, archive history, and marine wave connectors."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from app.core.http_client import safe_get_json
from app.core.logging_utils import get_logger

log = get_logger("dac.connectors.meteo")

_FORECAST = "https://api.open-meteo.com/v1/forecast"
_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
_MARINE = "https://marine-api.open-meteo.com/v1/marine"


async def fetch_meteo(lon: float, lat: float) -> dict[str, Any]:
    settings = get_settings()
    query = urlencode(
        {
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "current": "temperature_2m,wind_speed_10m,precipitation",
            "daily": "temperature_2m_max,precipitation_sum,wind_speed_10m_max",
            "forecast_days": "8",
            "timezone": "Europe/Rome",
        }
    )
    data = await safe_get_json(f"{_FORECAST}?{query}", timeout=settings.connector_timeout_seconds)
    if not isinstance(data, dict):
        raise ValueError("unexpected meteo payload")

    current = data.get("current") or {}
    daily = data.get("daily") or {}
    tmax_list = daily.get("temperature_2m_max") or []
    rain_list = daily.get("precipitation_sum") or []
    wind_list = daily.get("wind_speed_10m_max") or []

    tmax = float(tmax_list[0]) if tmax_list else float(current.get("temperature_2m") or 0)
    rain = float(rain_list[0]) if rain_list else float(current.get("precipitation") or 0)
    wind = float(wind_list[0]) if wind_list else float(current.get("wind_speed_10m") or 0)

    out = {
        "source": "open-meteo/forecast",
        "lon": lon,
        "lat": lat,
        "tmax_c": tmax,
        "rain_mm": rain,
        "wind_kmh": wind,
        "current_temp_c": current.get("temperature_2m"),
        "forecast_days": len(tmax_list),
        "daily": {
            "time": daily.get("time") or [],
            "tmax_c": tmax_list,
            "rain_mm": rain_list,
            "wind_kmh_max": wind_list,
        },
    }
    log.info("meteo_ok", extra={"lat": lat, "lon": lon})
    return out


async def fetch_meteo_history(lon: float, lat: float, *, days: int | None = None) -> dict[str, Any]:
    settings = get_settings()
    n = days or settings.connector_history_days
    n = max(7, min(n, 366))
    end = datetime.now(UTC).date() - timedelta(days=1)
    start = end - timedelta(days=n)
    query = urlencode(
        {
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "daily": "temperature_2m_max,precipitation_sum,wind_speed_10m_max",
            "timezone": "Europe/Rome",
        }
    )
    data = await safe_get_json(f"{_ARCHIVE}?{query}", timeout=settings.connector_timeout_seconds)
    if not isinstance(data, dict):
        raise ValueError("unexpected archive payload")
    daily = data.get("daily") or {}
    tmax = [float(x) for x in (daily.get("temperature_2m_max") or []) if x is not None]
    rain = [float(x) for x in (daily.get("precipitation_sum") or []) if x is not None]
    wind = [float(x) for x in (daily.get("wind_speed_10m_max") or []) if x is not None]

    def _avg(xs: list[float]) -> float | None:
        return round(sum(xs) / len(xs), 2) if xs else None

    out = {
        "source": "open-meteo/archive",
        "days": n,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "tmax_c_mean": _avg(tmax),
        "rain_mm_sum": round(sum(rain), 1) if rain else None,
        "wind_kmh_mean": _avg(wind),
        "rain_mm_max_day": max(rain) if rain else None,
    }
    log.info("meteo_history_ok", extra={"days": n})
    return out


_PANEL_DAILY = (
    "temperature_2m_max,temperature_2m_min,precipitation_sum,"
    "wind_speed_10m_max,wind_gusts_10m_max,wind_direction_10m_dominant,"
    "relative_humidity_2m_mean,cloud_cover_mean,sunshine_duration"
)
_PANEL_KEYS = (
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "wind_direction_10m_dominant",
    "relative_humidity_2m_mean",
    "cloud_cover_mean",
    "sunshine_duration",
)


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n == n else None  # NaN


def _rows_from_daily(daily: dict[str, Any]) -> list[dict[str, Any]]:
    times = daily.get("time") or []
    rows: list[dict[str, Any]] = []
    for i, raw_t in enumerate(times):
        t = str(raw_t)[:10]
        row: dict[str, Any] = {"t": t}
        for key in _PANEL_KEYS:
            series = daily.get(key) or []
            row[key] = _num(series[i]) if i < len(series) else None
        rows.append(row)
    return rows


def merge_daily_rows(*groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Later groups overwrite non-null fields (archive, then forecast)."""
    merged: dict[str, dict[str, Any]] = {}
    for group in groups:
        for row in group:
            t = str(row.get("t") or "")
            if not t:
                continue
            cur = merged.get(t) or {"t": t}
            for key in _PANEL_KEYS:
                if row.get(key) is not None:
                    cur[key] = row[key]
                else:
                    cur.setdefault(key, None)
            merged[t] = cur
    return [merged[k] for k in sorted(merged)]


def year_highlights(days: list[dict[str, Any]]) -> dict[str, Any]:
    """Same rules as the HTML wxRender 'eventi salienti'."""

    def pick(key: str, better) -> dict[str, Any] | None:
        best: dict[str, Any] | None = None
        for row in days:
            value = _num(row.get(key))
            if value is None:
                continue
            if best is None or better(value, float(best["_v"])):
                best = {"t": row.get("t"), "_v": value, "dir": _num(row.get("wind_direction_10m_dominant"))}
        return best

    hot = pick("temperature_2m_max", lambda x, y: x > y)
    cold = pick("temperature_2m_min", lambda x, y: x < y)
    wet = pick("precipitation_sum", lambda x, y: x > y)
    gust = pick("wind_gusts_10m_max", lambda x, y: x > y)

    def pack(row: dict[str, Any] | None, field: str) -> dict[str, Any] | None:
        if not row:
            return None
        out: dict[str, Any] = {"t": row["t"], field: round(float(row["_v"]), 1)}
        if field == "kmh":
            out["dir"] = row.get("dir")
        return out

    rain_total = 0.0
    rainy = hot_days = gust_days = 0
    best = run = 0
    end: str | None = None
    for row in days:
        rain = _num(row.get("precipitation_sum")) or 0.0
        rain_total += rain
        if rain >= 1:
            rainy += 1
            run = 0
        else:
            run += 1
            if run > best:
                best = run
                end = str(row.get("t") or "") or None
        tmax = _num(row.get("temperature_2m_max"))
        if tmax is not None and tmax >= 35:
            hot_days += 1
        g = _num(row.get("wind_gusts_10m_max"))
        if g is not None and g >= 60:
            gust_days += 1

    return {
        "hottest": pack(hot, "c"),
        "coldest": pack(cold, "c"),
        "wettest": pack(wet, "mm"),
        "max_gust": pack(gust, "kmh"),
        "rain_total_mm": round(rain_total),
        "rainy_days": rainy,
        "hot_days_35c": hot_days,
        "gust_days_60": gust_days,
        "dry_spell_days": best,
        "dry_spell_end": end,
    }


async def fetch_meteo_panel(lon: float, lat: float) -> dict[str, Any]:
    """Year-to-date archive + 7-day forecast, same fields as the HTML meteo panel."""
    settings = get_settings()
    today = datetime.now(ZoneInfo("Europe/Rome")).date()
    archive_end = today - timedelta(days=7)
    year_start = date(today.year, 1, 1)
    timeout = settings.connector_timeout_seconds

    async def _get(url: str) -> dict[str, Any] | None:
        try:
            data = await safe_get_json(url, timeout=timeout)
        except Exception as exc:
            log.warning("meteo_panel_partial", extra={"error": str(exc)[:180]})
            return None
        return data if isinstance(data, dict) else None

    forecast_q = urlencode(
        {
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m",
            "daily": _PANEL_DAILY,
            "past_days": "10",
            "forecast_days": "8",
            "timezone": "Europe/Rome",
        }
    )
    calls = [_get(f"{_FORECAST}?{forecast_q}")]
    if archive_end >= year_start:
        archive_q = urlencode(
            {
                "latitude": f"{lat:.5f}",
                "longitude": f"{lon:.5f}",
                "start_date": year_start.isoformat(),
                "end_date": archive_end.isoformat(),
                "daily": _PANEL_DAILY,
                "timezone": "Europe/Rome",
            }
        )
        calls.append(_get(f"{_ARCHIVE}?{archive_q}"))
    fetched = await asyncio.gather(*calls)
    forecast = fetched[0]
    archive = fetched[1] if len(fetched) > 1 else None
    if not forecast and not archive:
        raise ValueError("open-meteo panel unreachable")

    forecast_rows = _rows_from_daily((forecast or {}).get("daily") or {})
    archive_rows = _rows_from_daily((archive or {}).get("daily") or {})
    days = merge_daily_rows(archive_rows, forecast_rows)
    today_s = today.isoformat()
    history = [row for row in days if str(row["t"]) <= today_s]
    current = (forecast or {}).get("current") if isinstance((forecast or {}).get("current"), dict) else {}
    out = {
        "source": "open-meteo/forecast+archive",
        "today": today_s,
        "history_from": year_start.isoformat(),
        "archive_ok": bool(archive and archive_rows),
        "current": {
            "temperature_2m": _num((current or {}).get("temperature_2m")),
            "relative_humidity_2m": _num((current or {}).get("relative_humidity_2m")),
            "wind_speed_10m": _num((current or {}).get("wind_speed_10m")),
            "wind_direction_10m": _num((current or {}).get("wind_direction_10m")),
        },
        "days": days,
        "highlights": year_highlights(history),
    }
    log.info("meteo_panel_ok", extra={"days": len(days), "archive": out["archive_ok"]})
    return out


async def fetch_marine(lon: float, lat: float) -> dict[str, Any]:
    settings = get_settings()
    query = urlencode(
        {
            "latitude": f"{lat:.5f}",
            "longitude": f"{lon:.5f}",
            "current": "wave_height,wave_direction,wave_period",
            "daily": "wave_height_max",
            "forecast_days": "3",
            "timezone": "Europe/Rome",
        }
    )
    data = await safe_get_json(f"{_MARINE}?{query}", timeout=settings.connector_timeout_seconds)
    if not isinstance(data, dict):
        raise ValueError("unexpected marine payload")
    current = data.get("current") or {}
    daily = data.get("daily") or {}
    wh_max = daily.get("wave_height_max") or []
    out = {
        "source": "open-meteo/marine",
        "wave_height_m": current.get("wave_height"),
        "wave_direction_deg": current.get("wave_direction"),
        "wave_period_s": current.get("wave_period"),
        "wave_height_max_m": wh_max[0] if wh_max else None,
    }
    log.info("marine_ok")
    return out
