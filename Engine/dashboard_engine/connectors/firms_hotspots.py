"""NASA FIRMS active fire hotspots — monitoraggio ufficiale VIIRS/MODIS.

Fonte: https://firms.modaps.eosdis.nasa.gov/
Canale: CSV Active Fire Europe 24h/48h (senza MAP_KEY).

Prodotto: detection hotspot NRT (NON e' FWI EFFIS/CEMS). Naming:
`fire_hotspot_ufficiale_firms` — mai etichettare come FWI.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any

from app.core.config import get_settings
from app.core.http_client import safe_get_bytes
from app.core.logging_utils import get_logger

log = get_logger("dac.connectors.firms")

_BASE = "https://firms.modaps.eosdis.nasa.gov/data/active_fire"
_MAX_EVENTS = 80
_MAX_BYTES = 2_000_000

# Prefer Europe subsets (Italy covered); 48h then 24h
_SOURCES: tuple[tuple[str, str], ...] = (
    ("VIIRS_NOAA20", "noaa-20-viirs/csv/J1_VIIRS_C2_Europe_48h.csv"),
    ("VIIRS_NOAA21", "noaa-21-viirs/csv/J2_VIIRS_C2_Europe_48h.csv"),
    ("VIIRS_SNPP", "suomi-npp-viirs/csv/SUOMI_VIIRS_C2_Europe_48h.csv"),
    ("MODIS", "modis/csv/MODIS_C6_1_Europe_48h.csv"),
    ("VIIRS_NOAA20", "noaa-20-viirs/csv/J1_VIIRS_C2_Europe_24h.csv"),
    ("MODIS", "modis/csv/MODIS_C6_1_Europe_24h.csv"),
)


async def fetch_firms_hotspots(bbox: list[float]) -> dict[str, Any]:
    """Scarica hotspot FIRMS Europe e filtra sull'AOI bbox [w,s,e,n]."""
    settings = get_settings()
    west, south, east, north = (float(x) for x in bbox[:4])
    # piccolo padding costiero
    pad = 0.05
    west, south, east, north = west - pad, south - pad, east + pad, north + pad

    events: list[dict[str, Any]] = []
    errors: list[str] = []
    sources_ok: list[str] = []
    seen: set[str] = set()

    for source_name, path in _SOURCES:
        url = f"{_BASE}/{path}"
        try:
            raw = await safe_get_bytes(
                url,
                timeout=settings.connector_timeout_seconds,
                max_bytes=_MAX_BYTES,
            )
            chunk = _parse_firms_csv(raw, source=source_name)
            sources_ok.append(source_name)
        except Exception as exc:
            errors.append(f"{source_name}:{type(exc).__name__}")
            log.warning("firms_fetch_failed src=%s err=%s", source_name, type(exc).__name__)
            continue
        for ev in chunk:
            lon, lat = ev.get("lon"), ev.get("lat")
            if lon is None or lat is None:
                continue
            if not (west <= float(lon) <= east and south <= float(lat) <= north):
                continue
            key = f"{ev.get('satellite')}:{ev.get('acq_date')}:{ev.get('acq_time')}:{lon}:{lat}"
            if key in seen:
                continue
            seen.add(key)
            events.append(ev)

    events.sort(key=lambda e: float(e.get("frp") or 0), reverse=True)
    events = events[:_MAX_EVENTS]
    frp_sum = round(sum(float(e.get("frp") or 0) for e in events), 2)
    out = {
        "source": "nasa-firms",
        "product": "fire_hotspot_ufficiale_firms",
        "tipo": "ufficiale",
        "label": "NASA FIRMS VIIRS/MODIS — hotspot incendi in corso (NRT)",
        "endpoint": _BASE,
        "license": "NASA LANCE / FIRMS — credit NASA",
        "events": events,
        "count": len(events),
        "frp_sum_mw": frp_sum,
        "hotspot_signal": len(events) > 0,
        "sources_ok": sorted(set(sources_ok)),
        "partial_layer_errors": errors,
        "note": (
            "Detection satellite NRT ufficiale NASA FIRMS. "
            "NON e' FWI EFFIS/CEMS. Predittivita' via KBDI/Fosberg × meteo in fusion."
        ),
    }
    log.info("firms_ok", extra={"count": out["count"], "frp": frp_sum})
    return out


def _parse_firms_csv(raw: bytes, *, source: str) -> list[dict[str, Any]]:
    text = raw.decode("utf-8", errors="replace")
    if not text.strip() or "latitude" not in text.splitlines()[0].lower():
        return []
    reader = csv.DictReader(io.StringIO(text))
    out: list[dict[str, Any]] = []
    for row in reader:
        try:
            lat = float(row.get("latitude") or "")
            lon = float(row.get("longitude") or "")
        except ValueError:
            continue
        frp = _to_float(row.get("frp"))
        conf = row.get("confidence")
        out.append(
            {
                "lat": lat,
                "lon": lon,
                "acq_date": row.get("acq_date"),
                "acq_time": row.get("acq_time"),
                "satellite": row.get("satellite") or source,
                "instrument": source,
                "confidence": conf,
                "frp": frp,
                "daynight": row.get("daynight"),
                "brightness": _to_float(row.get("brightness") or row.get("bright_ti4")),
            }
        )
    return out


def _to_float(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def offline_firms_stub(*, lon: float, lat: float) -> dict[str, Any]:
    return {
        "source": "nasa-firms-offline",
        "product": "fire_hotspot_ufficiale_firms",
        "tipo": "ufficiale",
        "label": "NASA FIRMS (offline stub)",
        "events": [],
        "count": 0,
        "frp_sum_mw": 0.0,
        "hotspot_signal": False,
        "note": "offline fallback — nessun hotspot FIRMS",
        "aoi_hint": {"lon": lon, "lat": lat},
        "generated_at": datetime.now(UTC).isoformat(),
    }
