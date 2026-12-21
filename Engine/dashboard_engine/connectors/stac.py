"""Planetary Computer STAC search + mosaic register (map coverage)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import get_settings
from app.core.http_client import safe_post_json
from app.core.logging_utils import get_logger

log = get_logger("dac.connectors.stac")

_STAC_SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
_MOSAIC_REGISTER = "https://planetarycomputer.microsoft.com/api/data/v1/mosaic/register"


async def stac_search(
    *,
    collections: list[str],
    bbox: list[float],
    limit: int = 12,
    datetime_range: str | None = None,
    query: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    settings = get_settings()
    payload: dict[str, Any] = {
        "collections": collections,
        "bbox": bbox,
        "limit": min(limit, 24),
    }
    if datetime_range:
        payload["datetime"] = datetime_range
    if query:
        payload["query"] = query

    data = await safe_post_json(
        _STAC_SEARCH,
        payload,
        timeout=settings.connector_timeout_seconds,
    )
    if not isinstance(data, dict):
        raise ValueError("unexpected STAC payload")
    features = data.get("features") or []
    if not isinstance(features, list):
        raise ValueError("STAC features missing")
    log.info(
        "stac_ok",
        extra={"collections": ",".join(collections), "n": len(features)},
    )
    return features


async def register_s2_mosaic(
    bbox: list[float],
    *,
    days: int = 45,
    cloud_lt: float = 40.0,
) -> str | None:
    """Register a PC mosaic search covering the full AOI bbox (multi-MGRS).

    Single STAC items (~110 km) cannot fill provinces; mosaic tiles stitch
    all matching Sentinel-2 L2A scenes. Returns searchid or None on failure.
    """
    if len(bbox) < 4:
        return None
    settings = get_settings()
    payload: dict[str, Any] = {
        "collections": ["sentinel-2-l2a"],
        "bbox": [float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])],
        "datetime": recent_datetime_range(days=days),
        "query": {"eo:cloud_cover": {"lt": cloud_lt}},
    }
    try:
        data = await safe_post_json(
            _MOSAIC_REGISTER,
            payload,
            timeout=settings.connector_timeout_seconds,
        )
    except Exception as exc:
        log.warning("mosaic_register_failed err=%s", type(exc).__name__)
        return None
    if not isinstance(data, dict):
        return None
    searchid = data.get("searchid") or data.get("id")
    if not searchid:
        log.warning("mosaic_register_missing_searchid")
        return None
    log.info("mosaic_register_ok", extra={"searchid": str(searchid)[:48]})
    return str(searchid)


def recent_datetime_range(*, days: int = 60) -> str:
    end = datetime.now(UTC)
    start = end - timedelta(days=days)
    return f"{start.strftime('%Y-%m-%dT%H:%M:%SZ')}/{end.strftime('%Y-%m-%dT%H:%M:%SZ')}"


def feature_summary(features: list[dict[str, Any]]) -> dict[str, Any]:
    if not features:
        return {"count": 0, "latest_id": None, "latest_datetime": None}
    latest = max(features, key=lambda f: f.get("properties", {}).get("datetime") or "")
    props = latest.get("properties") or {}
    return {
        "count": len(features),
        "latest_id": latest.get("id"),
        "latest_datetime": props.get("datetime"),
        "eo_cloud_cover": props.get("eo:cloud_cover"),
    }
