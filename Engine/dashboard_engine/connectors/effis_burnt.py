"""EFFIS/CEMS Burnt Areas — storico ufficiale via WFS (sostituisce MODIS MCD64A1 proxy).

Fonte: https://forest-fire.emergency.copernicus.eu/
Endpoint: https://maps.effis.emergency.copernicus.eu/effis

Nota onesta: il prodotto BA e' mappatura osservata (NRT + storico), non una previsione.
La predittivita' nasce nell'Engine: BA x NDVI x meteo (T, vento, pioggia).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

from app.core.config import get_settings
from app.core.http_client import safe_get_bytes
from app.core.logging_utils import get_logger

log = get_logger("dac.connectors.effis_ba")

_EFFIS_WFS = "https://maps.effis.emergency.copernicus.eu/effis"
_MAX_FEATURES = 80
_MAX_BYTES = 2_500_000


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


async def fetch_effis_burnt_areas(bbox: list[float]) -> dict[str, Any]:
    """Query EFFIS burnt-area polygons intersecting AOI bbox [w,s,e,n]."""
    settings = get_settings()
    year = date.today().year
    type_names = [
        f"modis.ba.poly.{year}",
        f"modis.ba.poly.{year - 1}",
        "modis.ba.poly.season",
        "effis.nrt.ba.poly",
    ]
    events: list[dict[str, Any]] = []
    errors: list[str] = []
    for tn in type_names:
        try:
            chunk = await _wfs_burnt_polys(
                bbox,
                type_name=tn,
                timeout=settings.connector_timeout_seconds,
            )
            events.extend(chunk)
        except Exception as exc:
            errors.append(f"{tn}:{type(exc).__name__}")
            log.warning("effis_ba_layer_failed layer=%s err=%s", tn, type(exc).__name__)

    # Dedupe by id when present
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for ev in events:
        key = str(ev.get("id") or f"{ev.get('lon')}:{ev.get('lat')}:{ev.get('area_ha')}")
        if key in seen:
            continue
        seen.add(key)
        unique.append(ev)

    area_sum = round(sum(float(e.get("area_ha") or 0) for e in unique), 2)
    out = {
        "source": "effis-cems",
        "product": "burnt_area_ufficiale_effis",
        "tipo": "ufficiale",
        "label": "EFFIS Burnt Areas (CEMS) — storico/NRT ufficiale",
        "endpoint": _EFFIS_WFS,
        "license": "CC BY 4.0 — credit EFFIS/CEMS",
        "events": unique[:_MAX_FEATURES],
        "count": len(unique),
        "area_ha_sum": area_sum,
        "burn_product_available": len(unique) > 0,
        "layers_queried": type_names,
        "partial_layer_errors": errors,
        "note": (
            "Prodotto osservato (aree mappate), non forecast. "
            "Incrocio predittivo con meteo/NDVI nel motore di fusion."
        ),
    }
    log.info("effis_ba_ok", extra={"count": out["count"], "area_ha": area_sum})
    return out


async def _wfs_burnt_polys(
    bbox: list[float],
    *,
    type_name: str,
    timeout: float,
) -> list[dict[str, Any]]:
    west, south, east, north = (float(x) for x in bbox[:4])
    # MapServer EFFIS: bbox senza suffisso CRS (con ,EPSG:4326 torna vuoto)
    bbox_param = f"{west},{south},{east},{north}"
    query = urlencode(
        {
            "service": "WFS",
            "version": "1.1.0",
            "request": "GetFeature",
            "typeName": type_name,
            "bbox": bbox_param,
            "maxFeatures": str(_MAX_FEATURES),
        }
    )
    url = f"{_EFFIS_WFS}?{query}"
    raw = await safe_get_bytes(url, timeout=timeout, max_bytes=_MAX_BYTES)
    if b"Exception" in raw[:800] and b"featureMember" not in raw:
        raise ValueError("effis_wfs_exception")
    return _parse_burnt_gml(raw, layer=type_name)


def _parse_burnt_gml(raw: bytes, *, layer: str) -> list[dict[str, Any]]:
    # Allowlisted EFFIS host + bounded payload; MapServer GML is simple feature XML.
    root = ET.fromstring(raw)  # noqa: S314  # nosec B314 — allowlisted EFFIS GML, bounded payload
    out: list[dict[str, Any]] = []
    for member in root.iter():
        if _local(member.tag) != "featureMember":
            continue
        children = list(member)
        if not children:
            continue
        feat = children[0]
        props: dict[str, str] = {}
        coords_text = ""
        for child in feat:
            tag = _local(child.tag)
            if tag in {"msGeometry", "boundedBy"} or "geom" in tag.lower():
                coords_text = " ".join(child.itertext())
            elif child.text and child.text.strip():
                props[tag] = child.text.strip()
        lon, lat = _centroid_from_coords(coords_text)
        area = _to_float(props.get("AREA_HA"))
        out.append(
            {
                "id": props.get("id") or props.get("gml_id"),
                "layer": layer,
                "firedate": props.get("FIREDATE"),
                "finaldate": props.get("FINALDATE"),
                "country": props.get("COUNTRY"),
                "province": props.get("PROVINCE"),
                "commune": props.get("COMMUNE"),
                "area_ha": area,
                "class": props.get("CLASS"),
                "lon": lon,
                "lat": lat,
            }
        )
    return out


def _centroid_from_coords(text: str) -> tuple[float | None, float | None]:
    nums = [float(x) for x in text.replace(",", " ").split() if _is_float(x)]
    if len(nums) < 2:
        return None, None
    # GML often lon lat lon lat ...
    xs = nums[0::2]
    ys = nums[1::2]
    if not xs or not ys or len(xs) != len(ys):
        return None, None
    return round(sum(xs) / len(xs), 6), round(sum(ys) / len(ys), 6)


def _is_float(token: str) -> bool:
    try:
        float(token)
        return True
    except ValueError:
        return False


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def offline_effis_burnt_stub(*, lon: float, lat: float) -> dict[str, Any]:
    """Deterministic offline fallback — no live EFFIS."""
    return {
        "source": "effis-cems-offline",
        "product": "burnt_area_ufficiale_effis",
        "tipo": "ufficiale",
        "label": "EFFIS Burnt Areas (offline stub)",
        "events": [],
        "count": 0,
        "area_ha_sum": 0.0,
        "burn_product_available": False,
        "note": "offline fallback — nessun perimetro EFFIS",
        "aoi_hint": {"lon": lon, "lat": lat},
        "generated_at": datetime.now(UTC).isoformat(),
    }
