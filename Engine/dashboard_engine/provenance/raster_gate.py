"""Reject non-georeferenced / palette previews as analytical raster inputs."""

from __future__ import annotations

from pathlib import Path

# uint8 (and similar) single-band palette / RGB preview dtypes
_PREVIEW_DTYPES = frozenset({"uint8", "int8"})


def is_analysis_ready(path: str | Path) -> bool:
    """True only for georeferenced rasters with float-like values and nodata.

    A uint8 3-4 band palette/RGB product is almost always a preview and must
    not enter analytical calculations or statistics.
    """
    try:
        import rasterio
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "rasterio richiesto per is_analysis_ready — pip install rasterio"
        ) from exc

    p = Path(path)
    if not p.is_file():
        return False
    suffix = p.suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
        return False

    try:
        with rasterio.open(p) as src:
            if src.crs is None:
                return False
            if src.count < 1:
                return False
            dtype = str(src.dtypes[0]).lower()
            if dtype in _PREVIEW_DTYPES:
                return False
            if src.nodata is None:
                return False
            # Multi-band uint16 RGB still suspicious if >2 bands without float
            if src.count >= 3 and dtype.startswith("uint"):
                return False
            return True
    except Exception:
        return False


def assert_analysis_ready(path: str | Path) -> None:
    if not is_analysis_ready(path):
        raise ValueError(
            f"raster non analysis-ready (serve CRS + dtype non-uint8 + nodata): {path}"
        )
