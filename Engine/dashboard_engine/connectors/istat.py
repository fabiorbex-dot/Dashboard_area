"""ISTAT administrative AOI — confini ufficiali (comuni / province).

Geometrie statiche: alla prima risoluzione vengono salvate in
``Storage/.../reference/istat/{code}.geojson`` e riusate localmente
(nessun re-fetch se il file c'è). Fonte: ISTAT confini amministrativi
(rilascio packagato + API confini-amministrativi.it al primo miss).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.http_client import safe_get_json
from app.core.logging_utils import get_logger
from dashboard_engine.aoi_geom import approx_area_km2
from storage_client.safe_fs import safe_resolve

log = get_logger("dac.connectors.istat")

_CATALOG = Path(__file__).resolve().parents[1] / "data" / "istat_comuni.json"
_BOUNDARIES_DIR = Path(__file__).resolve().parents[1] / "data" / "istat_boundaries"
_ISTAT_RELEASE = "20250101"
_ISTAT_API = f"https://confini-amministrativi.it/api/v2/it/{_ISTAT_RELEASE}"
_FONTE = (
    "ISTAT confini delle unità amministrative a fini statistici "
    f"(rilascio {_ISTAT_RELEASE[:4]}-01-01; via confini-amministrativi.it)"
)


def load_catalog() -> dict[str, Any]:
    with _CATALOG.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("invalid ISTAT catalog")
    return data


def local_istat_path(istat_code: str) -> Path:
    """Absolute path under storage_root for a cached ISTAT GeoJSON (may not exist yet)."""
    code = str(istat_code).strip()
    settings = get_settings()
    return safe_resolve(settings.storage_root, f"reference/istat/{code}.geojson")


async def resolve_istat_aoi(istat_code: str) -> dict[str, Any]:
    """Resolve an ISTAT comune/province code to official WGS84 ring(s).

    Order (local-first, persist on first success):
    1. Storage ``reference/istat/{code}.geojson``
    2. Packaged GeoJSON / catalog
    3. Live API (only if missing locally) → write to Storage
    """
    code = str(istat_code).strip()
    if not code.isdigit() or not (2 <= len(code) <= 8):
        raise ValueError("invalid istat_code")

    # 1) Local durable cache — boundaries do not change between jobs
    cached = _read_local(code)
    if cached is not None:
        log.info("istat_local_hit", extra={"istat_code": code})
        return _from_geojson(code, cached, source="istat-local-cache")

    # Also try province aliases against local files
    for alt in _code_aliases(code):
        if alt == code:
            continue
        cached = _read_local(alt)
        if cached is not None:
            log.info("istat_local_hit", extra={"istat_code": code, "alias": alt})
            result = _from_geojson(code, cached, source="istat-local-cache")
            _persist_local(code, cached)
            return result

    # 2) Packaged GeoJSON (engine data/)
    for key in (code, *_code_aliases(code)):
        packaged = _BOUNDARIES_DIR / f"{key}.geojson"
        if packaged.is_file():
            geo = json.loads(packaged.read_text(encoding="utf-8"))
            _persist_local(code, geo)
            if key != code:
                _persist_local(key, geo)
            log.info("istat_packaged_seeded", extra={"istat_code": code})
            return _from_geojson(code, geo, source="istat-packaged-geojson")

    # 3) Packaged catalog rings → materialize Feature and seed local cache
    catalog = load_catalog()
    entry = _catalog_entry(catalog, code)
    if entry is not None:
        result = _from_catalog_entry(code, entry, source="istat-catalog-ufficiale")
        geo = _feature_from_resolved(result, entry)
        _persist_local(code, geo)
        log.info("istat_catalog_seeded", extra={"istat_code": code})
        return result

    # 4) Live fetch once, then local forever
    settings = get_settings()
    if not settings.use_live_connectors:
        raise ValueError(f"istat geometry not available for code: {code}")

    geo = await _fetch_live(code)
    _persist_local(code, geo)
    log.info("istat_live_seeded", extra={"istat_code": code})
    return _from_geojson(code, geo, source="istat-live-api")


def _code_aliases(code: str) -> list[str]:
    """Province/UTS aliases: 75 ↔ 075; 110/272 kept as-is."""
    out: list[str] = [code]
    if code.isdigit() and len(code) <= 3:
        out.append(str(int(code)))
        out.append(f"{int(code):03d}")
    seen: set[str] = set()
    ordered: list[str] = []
    for c in out:
        if c not in seen:
            seen.add(c)
            ordered.append(c)
    return ordered


def _catalog_entry(catalog: dict[str, Any], code: str) -> dict[str, Any] | None:
    if code in catalog:
        return catalog[code]
    for alt in _code_aliases(code):
        if alt in catalog:
            return catalog[alt]
    return None


def _read_local(code: str) -> dict[str, Any] | None:
    try:
        path = local_istat_path(code)
    except ValueError:
        return None
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.warning("istat_local_corrupt", extra={"istat_code": code})
        return None
    return data if isinstance(data, dict) else None


def _persist_local(code: str, geo: dict[str, Any]) -> None:
    """Write GeoJSON once; skip if already present (immutable administrative limits)."""
    try:
        path = local_istat_path(code)
    except ValueError:
        return
    if path.is_file():
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(geo, ensure_ascii=False), encoding="utf-8")
        log.info("istat_local_saved", extra={"istat_code": code, "path": str(path)})
    except OSError:
        log.warning("istat_cache_write_failed", extra={"istat_code": code})


def _feature_from_resolved(resolved: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    """Build a Feature GeoJSON from catalog rings for durable local cache."""
    rings = resolved.get("rings") or [resolved["ring"]]
    if len(rings) == 1:
        geometry: dict[str, Any] = {"type": "Polygon", "coordinates": [rings[0]]}
    else:
        geometry = {"type": "MultiPolygon", "coordinates": [[r] for r in rings]}
    return {
        "type": "Feature",
        "properties": {
            "comune": resolved.get("name") if resolved.get("level") == "comune" else None,
            "den_uts": resolved.get("name") if resolved.get("level") == "provincia" else None,
            "den_prov": resolved.get("province"),
            "den_reg": resolved.get("region"),
            "sigla": resolved.get("province"),
            "pro_com": entry.get("pro_com"),
            "pro_com_t": entry.get("pro_com_t") or resolved.get("istat_code"),
            "cod_prov": entry.get("cod_prov"),
            "release": resolved.get("release") or _ISTAT_RELEASE,
            "fonte": resolved.get("fonte") or _FONTE,
            "tipo": "ufficiale",
        },
        "geometry": geometry,
    }


def _from_catalog_entry(code: str, entry: dict[str, Any], *, source: str) -> dict[str, Any]:
    ring = entry.get("ring") or []
    if not isinstance(ring, list) or len(ring) < 4:
        raise ValueError("invalid catalog ring")
    ring = _close_ring([[float(p[0]), float(p[1])] for p in ring])
    rings_raw = entry.get("rings")
    rings: list[list[list[float]]]
    if isinstance(rings_raw, list) and rings_raw:
        rings = [_close_ring([[float(p[0]), float(p[1])] for p in r]) for r in rings_raw]
    else:
        rings = [ring]
    log.info("istat_catalog_hit", extra={"istat_code": code, "level": entry.get("level")})
    return {
        "source": source,
        "istat_code": code,
        "name": entry.get("name"),
        "province": entry.get("province"),
        "region": entry.get("region"),
        "level": entry.get("level") or "comune",
        "tipo": entry.get("tipo") or "ufficiale",
        "fonte": entry.get("fonte") or _FONTE,
        "release": entry.get("release") or _ISTAT_RELEASE,
        "crs": entry.get("crs") or "EPSG:4326",
        "ring": ring,
        "rings": rings,
        "area_km2_approx": entry.get("area_km2_approx")
        or round(sum(approx_area_km2(r) for r in rings), 3),
        "cached_local": True,
    }


def _from_geojson(code: str, geo: dict[str, Any], *, source: str) -> dict[str, Any]:
    feature = _as_feature(geo)
    props = feature.get("properties") if isinstance(feature.get("properties"), dict) else {}
    geom = feature.get("geometry") or {}
    rings = [_close_ring(r) for r in _exterior_rings(geom)]
    if not rings:
        raise ValueError("empty istat geometry")
    ring = max(rings, key=approx_area_km2)
    level = "provincia" if not props.get("pro_com") and (
        props.get("cod_prov") is not None or props.get("cod_uts") is not None
    ) else "comune"
    name = props.get("comune") or props.get("den_uts") or props.get("den_prov")
    return {
        "source": source,
        "istat_code": code,
        "name": name,
        "province": props.get("sigla") or props.get("den_prov"),
        "region": props.get("den_reg"),
        "level": level,
        "tipo": "ufficiale",
        "fonte": props.get("fonte") or _FONTE,
        "release": props.get("release") or _ISTAT_RELEASE,
        "crs": "EPSG:4326",
        "ring": ring,
        "rings": rings,
        "area_km2_approx": round(sum(approx_area_km2(r) for r in rings), 3),
        "cached_local": source == "istat-local-cache",
    }


async def _fetch_live(code: str) -> dict[str, Any]:
    """Fetch single comune (6-digit) or UTS/province (2–3 digit) GeoJSON."""
    if len(code) >= 6:
        url = f"{_ISTAT_API}/comuni/{code}.geo.json"
    else:
        tid = str(int(code))
        url = f"{_ISTAT_API}/unita-territoriali-sovracomunali/{tid}.geo.json"
    data = await safe_get_json(url, timeout=get_settings().connector_timeout_seconds)
    if not isinstance(data, dict):
        raise ValueError("invalid istat live response")
    return data


def _as_feature(geo: dict[str, Any]) -> dict[str, Any]:
    g = geo
    if g.get("type") == "FeatureCollection":
        feats = g.get("features") or []
        if not feats:
            raise ValueError("empty FeatureCollection")
        g = feats[0]
    if g.get("type") == "Feature":
        return g
    if g.get("type") in {"Polygon", "MultiPolygon"}:
        return {"type": "Feature", "properties": {}, "geometry": g}
    raise ValueError("unsupported geojson")


def _exterior_rings(geom: dict[str, Any]) -> list[list[list[float]]]:
    gtype = geom.get("type")
    coords = geom.get("coordinates")
    if gtype == "Polygon":
        return [coords[0]]
    if gtype == "MultiPolygon":
        return [poly[0] for poly in coords]
    raise ValueError("unsupported geojson geometry")


def _close_ring(ring: list[list[float]]) -> list[list[float]]:
    if len(ring) < 4:
        raise ValueError("degenerate ring")
    for lon, lat in ring:
        if not (-180 <= float(lon) <= 180 and -90 <= float(lat) <= 90):
            raise ValueError("coordinates out of bounds")
    out = [[float(lon), float(lat)] for lon, lat in ring]
    if out[0] != out[-1]:
        out = [*out, out[0]]
    return out


def _ring_from_geojson(geo: dict[str, Any]) -> list[list[float]]:
    """Backward-compatible helper used by tests / callers expecting a single ring."""
    return _from_geojson("000000", geo, source="helper")["ring"]
