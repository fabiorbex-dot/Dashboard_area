"""EDO CDI class parsing + fusion with meteo."""

from __future__ import annotations

from dashboard_engine.connectors.edo_drought import (
    CDI_CLASSES,
    _raster_mode_share,
    offline_edo_drought_stub,
)
from dashboard_engine.fusion import fuse_evidence


def _tiny_uint8_geotiff(values: list[list[int]]) -> bytes:
    """Build an in-memory 1-band GeoTIFF for parser tests."""
    import numpy as np
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin

    arr = np.asarray(values, dtype="uint8")
    h, w = arr.shape
    transform = from_origin(17.9, 40.4, 0.04, 0.04)
    profile = {
        "driver": "GTiff",
        "height": h,
        "width": w,
        "count": 1,
        "dtype": "uint8",
        "crs": "EPSG:4326",
        "transform": transform,
    }
    with MemoryFile() as mem:
        with mem.open(**profile) as ds:
            ds.write(arr, 1)
        return mem.read()


def test_cdi_class_table_complete() -> None:
    assert set(CDI_CLASSES) == {0, 1, 2, 3, 4, 5, 6}
    assert CDI_CLASSES[3]["code"] == "alert"


def test_raster_mode_share_cdi() -> None:
    raw = _tiny_uint8_geotiff([[1, 1, 2], [2, 3, 3], [3, 0, 0]])
    stats = _raster_mode_share(raw, nodata_values=())
    assert stats["pixels"] == 9
    assert stats["mode"] == 3
    assert "3" in stats["share"]


def test_offline_stub() -> None:
    stub = offline_edo_drought_stub(lon=18.0, lat=40.0)
    assert stub["product"] == "cdi_ufficiale_edo"
    assert stub["cdi_drought_active"] is False


def test_fusion_cdi_times_meteo() -> None:
    ctx = {
        "lon": 18.05,
        "lat": 40.05,
        "ndvi": 0.5,
        "rain_mm": 0.0,
        "tmax_c": 35.0,
        "wind_kmh": 40.0,
        "modules": ["cdi", "fire", "vci"],
        "cdi": {
            "source": "edo-cems",
            "product": "cdi_ufficiale_edo",
            "cdi_class": 3,
            "cdi_code": "alert",
            "cdi_label": "Alert — anomalia vegetazione",
            "cdi_drought_active": True,
            "cdi_severity": 4,
        },
        "vci": 20.0,
        "ndvi_zscore": -1.5,
        "fire_hotspots": {"hotspot_signal": False},
    }
    points = fuse_evidence(ctx)
    cdi_pts = [p for p in points if p.module == "cdi"]
    assert cdi_pts
    assert "CDI" in cdi_pts[0].summary
    assert any(p.module == "fire" for p in points)
    assert any(p.module == "vci" for p in points)
