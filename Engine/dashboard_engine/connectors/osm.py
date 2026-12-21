"""OpenStreetMap basemap helpers (tile templates — no scraping)."""

from __future__ import annotations

from typing import Any


def basemap_config(bbox: list[float] | None = None) -> dict[str, Any]:
    """Return safe OSM basemap descriptors for Frontend / PDF map frames.

    Tiles are fetched by the client map library from allowlisted hosts.
    """
    return {
        "source": "openstreetmap",
        "attribution": "© OpenStreetMap contributors",
        "tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "min_zoom": 5,
        "max_zoom": 19,
        "bbox": bbox,
        "usage": "basemap-only",
    }
