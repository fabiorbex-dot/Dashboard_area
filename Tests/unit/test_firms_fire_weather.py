"""FIRMS CSV parse + KBDI/Fosberg + fusion incendi in corso."""

from __future__ import annotations

from dashboard_engine.connectors.fire_weather import (
    _kbdi_series,
    fosberg_ffwi_celsius,
    offline_fire_weather_stub,
)
from dashboard_engine.connectors.firms_hotspots import _parse_firms_csv, offline_firms_stub
from dashboard_engine.fusion import fuse_evidence

_SAMPLE_CSV = b"""latitude,longitude,brightness,scan,track,acq_date,acq_time,satellite,confidence,version,bright_t31,frp,daynight
40.15,18.05,320.1,1.0,1.0,2026-12-09,1230,N,80,2.0NRT,290.0,12.5,D
41.00,18.00,310.0,1.0,1.0,2026-12-09,1230,N,50,2.0NRT,280.0,3.0,D
"""


def test_parse_firms_csv() -> None:
    rows = _parse_firms_csv(_SAMPLE_CSV, source="MODIS")
    assert len(rows) == 2
    assert rows[0]["frp"] == 12.5
    assert rows[0]["lon"] == 18.05


def test_fosberg_and_kbdi_math() -> None:
    # Hot dry windy → elevated index
    hot = fosberg_ffwi_celsius(38.0, 15.0, 12.0)
    cool = fosberg_ffwi_celsius(18.0, 70.0, 2.0)
    assert hot > cool
    # Dry spin-up
    series = [(35.0, 0.0)] * 40 + [(30.0, 0.0)] * 20
    kbdi = _kbdi_series(series, annual_precip_mm=550.0)
    assert 0 <= kbdi <= 800
    assert kbdi > 50


def test_offline_stubs() -> None:
    f = offline_firms_stub(lon=18.0, lat=40.0)
    assert f["product"] == "fire_hotspot_ufficiale_firms"
    w = offline_fire_weather_stub(lon=18.0, lat=40.0)
    assert w["product"] == "fire_weather_proxy_kbdi_fosberg"


def test_fusion_firms_and_kbdi() -> None:
    ctx = {
        "lon": 18.05,
        "lat": 40.15,
        "modules": ["fire"],
        "ndvi": 0.5,
        "rain_mm": 0.0,
        "tmax_c": 35.0,
        "wind_kmh": 35.0,
        "fire_hotspots": {
            "source": "nasa-firms",
            "product": "fire_hotspot_ufficiale_firms",
            "hotspot_signal": True,
            "count": 2,
            "frp_sum_mw": 80.0,
            "events": [{"lon": 18.05, "lat": 40.15, "frp": 40}],
        },
        "fire_weather": {
            "source": "open-meteo/era5+forecast",
            "kbdi": 520.0,
            "ffwi": 40.0,
            "mffwi": 55.0,
            "danger_level": "molto_alto",
        },
    }
    points = fuse_evidence(ctx)
    fire_pts = [p for p in points if p.module == "fire"]
    assert fire_pts
    assert "FIRMS" in fire_pts[0].summary or "Incendi" in fire_pts[0].summary
    assert fire_pts[0].level in {"ALTA", "MEDIA"}
