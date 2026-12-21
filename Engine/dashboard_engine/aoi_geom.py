"""AOI geometry helpers — centroid / bbox for connector queries."""

from __future__ import annotations

import math
from typing import Any


def ring_from_aoi(aoi: dict[str, Any]) -> list[list[float]]:
    if aoi.get("kind") == "polygon" and aoi.get("polygon"):
        coords = aoi["polygon"].get("coordinates") or []
        if len(coords) >= 4:
            return coords
    # Default case-study bbox around Nardò (LE) when only ISTAT code is known (geometry later)
    return [
        [17.95, 40.12],
        [18.12, 40.12],
        [18.12, 40.25],
        [17.95, 40.25],
        [17.95, 40.12],
    ]


def centroid(ring: list[list[float]]) -> tuple[float, float]:
    pts = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
    if not pts:
        return 18.03, 40.18
    lon = sum(p[0] for p in pts) / len(pts)
    lat = sum(p[1] for p in pts) / len(pts)
    return lon, lat


def bbox(ring: list[list[float]], *, pad_deg: float = 0.01) -> list[float]:
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    return [
        min(lons) - pad_deg,
        min(lats) - pad_deg,
        max(lons) + pad_deg,
        max(lats) + pad_deg,
    ]


def sample_window(
    bbox_wsen: list[float],
    *,
    half_deg: float = 0.08,
    span_trigger_deg: float = 0.35,
) -> list[float]:
    """For large AOI (province), crop scalar EO samples around the centroid.

    Map tiles still use the full AOI bbox; mean-of-128px over 3000–7000 km² is
    not usable for predictive thresholds.
    """
    west, south, east, north = (float(x) for x in bbox_wsen[:4])
    span = max(east - west, north - south)
    if span <= span_trigger_deg:
        return [west, south, east, north]
    clon = (west + east) / 2.0
    clat = (south + north) / 2.0
    return [
        clon - half_deg,
        clat - half_deg,
        clon + half_deg,
        clat + half_deg,
    ]


def approx_area_km2(ring: list[list[float]]) -> float:
    pts = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
    if len(pts) < 3:
        return 0.0
    lat0 = sum(p[1] for p in pts) / len(pts)
    k, ky = 111.32, 110.54
    cl0 = math.cos(math.radians(lat0))
    area = 0.0
    closed = [*pts, pts[0]]
    for i in range(len(closed) - 1):
        x0, y0 = closed[i][0] * k * cl0, closed[i][1] * ky
        x1, y1 = closed[i + 1][0] * k * cl0, closed[i + 1][1] * ky
        area += x0 * y1 - x1 * y0
    return abs(area) / 2.0
