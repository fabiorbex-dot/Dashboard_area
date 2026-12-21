"""CMEMS Chl-a WMTS helpers + fusion with meteo/waves."""

from __future__ import annotations

from dashboard_engine.connectors.cmems_chl import (
    _lonlat_to_mercator_tile,
    _sea_biased_points,
    offline_cmems_chl_stub,
)
from dashboard_engine.fusion import fuse_evidence
from dashboard_engine.modules import resolve_enabled_modules


def test_tile_math_stable() -> None:
    col, row, i, j = _lonlat_to_mercator_tile(17.95, 40.12, 8)
    assert 0 <= col < 256
    assert 0 <= row < 256
    assert 0 <= i < 256
    assert 0 <= j < 256


def test_sea_biased_points_include_centroid() -> None:
    pts = _sea_biased_points(17.8, 40.0, 18.2, 40.3, 18.0, 40.15)
    assert pts[0] == (18.0, 40.15)
    assert len(pts) >= 3


def test_offline_stub() -> None:
    stub = offline_cmems_chl_stub(lon=18.0, lat=40.0)
    assert stub["product"] == "chl_a_ufficiale_cmems"
    assert stub["chl_a_mg_m3"] is not None


def test_ndci_alias_maps_to_chl_module() -> None:
    enabled = resolve_enabled_modules({"modules": ["ndci", "fire"]})
    assert "chl" in enabled
    assert "ndci" not in enabled


def test_fusion_chl_forecast_times_meteo() -> None:
    ctx = {
        "lon": 17.95,
        "lat": 40.12,
        "modules": ["chl"],
        "chl_a_mg_m3": 0.9,
        "chl_a_forecast_mg_m3": 1.5,
        "chl": {
            "source": "cmems",
            "product": "chl_a_ufficiale_cmems",
            "monitoring": {"lon": 17.95, "lat": 40.11},
        },
        "tmax_c": 25.0,
        "rain_mm": 0.0,
        "wind_kmh": 12.0,
        "marine": {"wave_height_m": 0.5},
    }
    points = fuse_evidence(ctx)
    chl_pts = [p for p in points if p.module == "chl"]
    assert chl_pts
    assert "CMEMS" in chl_pts[0].summary
    assert chl_pts[0].level in {"ALTA", "MEDIA", "BASSA"}
