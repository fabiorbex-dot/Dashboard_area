from dashboard_engine.connectors.coastal_erosion import (
    correlate_coastal_erosion,
    offline_coastal_erosion_stub,
)
from dashboard_engine.fusion import fuse_evidence
from dashboard_engine.modules import resolve_enabled_modules


def test_correlate_mndwi_times_rough_sea() -> None:
    mon = {"mndwi": 0.12, "dmndwi": 0.10}
    mar = {
        "wave_height_m": 1.8,
        "wave_height_max_7d_m": 2.6,
        "swell_wave_height_max_7d_m": 1.7,
        "rough_sea_hours_hs_ge_1_5": 18,
    }
    pack = correlate_coastal_erosion(mon, mar)
    assert pack["monitoring_active"] is True
    assert pack["predictive_active"] is True
    assert pack["combined"] is True
    assert pack["severity"] >= 3
    assert "forecast_mare_mosso" in pack["drivers"]


def test_offline_coast_stub() -> None:
    stub = offline_coastal_erosion_stub(lon=18.05, lat=40.15)
    assert stub["product"] == "coastal_erosion_proxy_mndwi_marine"
    assert stub["tipo"] == "proxy"
    assert stub["monitoring"]["dmndwi"] is not None
    assert stub["predictive"]["wave_height_max_7d_m"] is not None
    assert stub["correlation"]["combined"] is True


def test_marine_alias_maps_to_coast() -> None:
    enabled = resolve_enabled_modules({"modules": ["marine", "fire"]})
    assert "coast" in enabled
    assert "marine" not in enabled


def test_fusion_coast_module() -> None:
    stub = offline_coastal_erosion_stub(lon=18.05, lat=40.15)
    ctx = {
        "lon": 18.03,
        "lat": 40.18,
        "modules": ["coast"],
        "coast": stub,
        "marine": {
            "wave_height_m": stub["predictive"]["wave_height_m"],
            "from_coast": True,
        },
        "rain_mm": 2,
        "tmax_c": 22,
        "wind_kmh": 12,
    }
    points = fuse_evidence(ctx)
    coast_pts = [p for p in points if p.module == "coast"]
    assert coast_pts
    assert "Erosione costiera" in coast_pts[0].summary
    assert coast_pts[0].level in {"BASSA", "MEDIA", "ALTA"}
