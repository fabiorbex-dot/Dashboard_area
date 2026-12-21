"""Pin Sentinel scenes per AOI until a newer useful scene exists.

Optical indices (NDVI, NDWI, NBR, MNDWI) share one Sentinel-2 pin.
SAR uses a separate Sentinel-1 pin. Local file:
``Storage/reference/scenes/{istat_code}.json``.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from app.core.logging_utils import get_logger
from dashboard_engine.connectors.reference_store import load_json, safe_cache_key, save_json
from dashboard_engine.connectors.stac import (
    feature_summary,
    recent_datetime_range,
    register_s2_mosaic,
    stac_search,
)

log = get_logger("dac.scene_pin")

SCENE_ALGO = "s2-cloud40-mosaic45-s1-v1"
_locks: dict[str, asyncio.Lock] = {}


def _lock(key: str) -> asyncio.Lock:
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    return lock


async def ensure_s2(cache_key: str | None, bbox: list[float]) -> dict[str, Any] | None:
    """Return the pinned S2 scene. ``reused`` is true when no newer cloudy-clear scene exists."""
    key = safe_cache_key(cache_key)
    if key is None:
        return None
    async with _lock(key):
        doc = load_json("scenes", key) or {}
        s2 = doc.get("s2") if isinstance(doc.get("s2"), dict) else {}
        if s2.get("algo") == SCENE_ALGO and s2.get("item_id"):
            newer = await _has_newer(
                bbox,
                collection="sentinel-2-l2a",
                after=str(s2.get("datetime") or ""),
                item_id=str(s2.get("item_id")),
                query={"eo:cloud_cover": {"lt": 40}},
            )
            if not newer:
                log.info("scene_pin_hit", extra={"key": key, "sensor": "s2"})
                return {**s2, "reused": True}
        selected = await _select_s2(bbox)
        if selected is None:
            if s2.get("item_id"):
                log.info("scene_pin_keep_previous", extra={"key": key, "sensor": "s2"})
                return {**s2, "reused": True}
            return None
        if s2.get("item_id") == selected["item_id"] and isinstance(s2.get("scalars"), dict):
            selected["scalars"] = s2["scalars"]
        doc["s2"] = selected
        save_json("scenes", key, doc)
        log.info(
            "scene_pin_refresh",
            extra={"key": key, "sensor": "s2", "item": str(selected.get("item_id"))[:48]},
        )
        return {**selected, "reused": False}


async def ensure_s1(cache_key: str | None, bbox: list[float]) -> dict[str, Any] | None:
    key = safe_cache_key(cache_key)
    if key is None:
        return None
    async with _lock(key):
        doc = load_json("scenes", key) or {}
        s1 = doc.get("s1") if isinstance(doc.get("s1"), dict) else {}
        if s1.get("algo") == SCENE_ALGO and s1.get("item_id"):
            newer = await _has_newer(
                bbox,
                collection="sentinel-1-rtc",
                after=str(s1.get("datetime") or ""),
                item_id=str(s1.get("item_id")),
                query=None,
            )
            if not newer:
                log.info("scene_pin_hit", extra={"key": key, "sensor": "s1"})
                return {**s1, "reused": True}
        features = await stac_search(
            collections=["sentinel-1-rtc"],
            bbox=bbox,
            limit=6,
            datetime_range=recent_datetime_range(days=60),
        )
        summary = feature_summary(features)
        item_id = summary.get("latest_id")
        if not item_id:
            if s1.get("item_id"):
                return {**s1, "reused": True}
            return None
        selected = {
            "algo": SCENE_ALGO,
            "item_id": str(item_id),
            "datetime": summary.get("latest_datetime"),
            "vv_db_approx": s1.get("vv_db_approx") if s1.get("item_id") == item_id else None,
            "vv_ready": bool(s1.get("vv_ready")) and s1.get("item_id") == item_id,
        }
        doc["s1"] = selected
        save_json("scenes", key, doc)
        log.info("scene_pin_refresh", extra={"key": key, "sensor": "s1"})
        return {**selected, "reused": False}


async def merge_s2_scalars(cache_key: str | None, patch: dict[str, Any]) -> None:
    key = safe_cache_key(cache_key)
    if key is None or not patch:
        return
    async with _lock(key):
        doc = load_json("scenes", key) or {}
        s2 = doc.get("s2") if isinstance(doc.get("s2"), dict) else None
        if not s2:
            return
        scalars = s2.get("scalars") if isinstance(s2.get("scalars"), dict) else {}
        scalars.update(patch)
        s2["scalars"] = scalars
        doc["s2"] = s2
        save_json("scenes", key, doc)


async def merge_s1_sample(cache_key: str | None, vv_db_approx: float | None) -> None:
    key = safe_cache_key(cache_key)
    if key is None:
        return
    async with _lock(key):
        doc = load_json("scenes", key) or {}
        s1 = doc.get("s1") if isinstance(doc.get("s1"), dict) else None
        if not s1:
            return
        s1["vv_db_approx"] = vv_db_approx
        s1["vv_ready"] = True
        doc["s1"] = s1
        save_json("scenes", key, doc)


async def _select_s2(bbox: list[float]) -> dict[str, Any] | None:
    features = await stac_search(
        collections=["sentinel-2-l2a"],
        bbox=bbox,
        limit=12,
        datetime_range=recent_datetime_range(days=60),
        query={"eo:cloud_cover": {"lt": 40}},
    )
    ranked = sorted(
        features,
        key=lambda f: (f.get("properties") or {}).get("eo:cloud_cover", 100),
    )
    if not ranked or not ranked[0].get("id"):
        return None
    best = ranked[0]
    props = best.get("properties") or {}
    hist = await stac_search(
        collections=["sentinel-2-l2a"],
        bbox=bbox,
        limit=16,
        datetime_range=recent_datetime_range(days=365),
        query={"eo:cloud_cover": {"lt": 40}},
    )
    hist_sorted = sorted(
        hist,
        key=lambda f: (f.get("properties") or {}).get("datetime") or "",
    )
    item_id = str(best["id"])
    hist_ids: list[str] = []
    for feat in hist_sorted:
        fid = feat.get("id")
        if fid and str(fid) not in hist_ids:
            hist_ids.append(str(fid))
    hist_ids = [i for i in hist_ids if i != item_id] + [item_id]
    mosaic_id = await register_s2_mosaic(bbox)
    return {
        "algo": SCENE_ALGO,
        "item_id": item_id,
        "datetime": props.get("datetime"),
        "cloud": props.get("eo:cloud_cover"),
        "hist_ids": hist_ids[-8:],
        "mosaic_search_id": mosaic_id,
        "scalars": {},
    }


async def _has_newer(
    bbox: list[float],
    *,
    collection: str,
    after: str,
    item_id: str,
    query: dict[str, Any] | None,
) -> bool:
    if not after:
        return True
    end = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    features = await stac_search(
        collections=[collection],
        bbox=bbox,
        limit=8,
        datetime_range=f"{after}/{end}",
        query=query,
    )
    for feat in features:
        fid = feat.get("id")
        dt = str((feat.get("properties") or {}).get("datetime") or "")
        if fid and str(fid) != item_id and dt > after:
            return True
    return False
