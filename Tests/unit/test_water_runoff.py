from dashboard_engine.connectors.water_runoff import (
    build_water_runoff_pack,
    correlate_water_runoff,
    offline_water_runoff_stub,
    scs_runoff_mm,
)
from dashboard_engine.fusion import fuse_evidence
from dashboard_engine.hydrology import HydroThresholds, analyze_dem_grid
from dashboard_engine.modules import resolve_enabled_modules


def test_scs_cn_runoff_formula() -> None:
    # Classic check: with CN=80, P=50mm → Q > 0 and < P
    q = scs_runoff_mm(50.0, 80.0)
    assert 0 < q < 50
    assert scs_runoff_mm(5.0, 80.0) == 0.0  # below Ia


def test_hydrology_exposes_twi_hand_flow() -> None:
    w = h = 7
    elev: list[float | None] = []
    for y in range(h):
        for x in range(w):
            # Gentle slope + central depression
            base = 20.0 - 0.4 * y
            if abs(x - 3) <= 1 and abs(y - 4) <= 1:
                elev.append(base - 3.0)
            else:
                elev.append(base)
    out = analyze_dem_grid(
        elev,
        width=w,
        height=h,
        bbox=[18.0, 40.0, 18.05, 40.05],
        thresholds=HydroThresholds(pit_depth_m=1.0, accumulation_cells=3.0, max_pits=10),
    )
    assert out["twi"]["max"] is not None
    assert out["hand"]["min_m"] is not None
    assert out["flow_accumulation"]["max_cells"] is not None
    assert "hotspots" in out


def test_correlate_runoff_monitoring_times_scs() -> None:
    mon = {
        "twi": {"max": 9.2},
        "hand": {"min_m": 0.6},
        "flow_accumulation": {"stream_cells": 12},
        "closed_depressions": {"count": 2, "max_depth_m": 2.8},
        "ndwi_wet": False,
    }
    pred = {
        "runoff_mm": 18.0,
        "forecast_rain_mm": 30.0,
        "amc": "III",
    }
    pack = correlate_water_runoff(mon, pred)
    assert pack["monitoring_active"] is True
    assert pack["predictive_active"] is True
    assert pack["combined"] is True
    assert pack["severity"] >= 3
    assert "SCS_CN_deflusso" in pack["drivers"]


def test_offline_runoff_stub() -> None:
    stub = offline_water_runoff_stub(lon=18.05, lat=40.15)
    assert stub["product"] == "water_runoff_proxy_dem_scs_cn"
    assert stub["monitoring"]["twi"]["max"] is not None
    assert stub["predictive"]["runoff_mm"] is not None
    assert stub["correlation"]["combined"] is True


def test_dem_alias_maps_to_runoff() -> None:
    enabled = resolve_enabled_modules({"modules": ["dem", "fire"]})
    assert "runoff" in enabled
    assert "dem" not in enabled


def test_fusion_runoff_module() -> None:
    stub = offline_water_runoff_stub(lon=18.05, lat=40.15)
    ctx = {
        "lon": 18.03,
        "lat": 40.18,
        "modules": ["runoff"],
        "runoff": stub,
        "rain_mm": 22,
        "tmax_c": 20,
        "wind_kmh": 10,
    }
    points = fuse_evidence(ctx)
    runoff_pts = [p for p in points if p.module == "runoff"]
    assert runoff_pts
    assert "Deflusso" in runoff_pts[0].summary
    assert runoff_pts[0].level in {"BASSA", "MEDIA", "ALTA"}


def test_build_pack_from_dem_and_era5() -> None:
    dem = {
        "source": "planetary-computer/cop-dem-glo-30",
        "dem_pits": [{"lon": 18.0, "lat": 40.0, "depth": 3.0, "ha": 0.5, "catchHa": 8.0}],
        "flow_cells": 20,
        "hydro": {
            "twi": {"max": 10.0, "p90": 8.5, "mean": 5.0},
            "hand": {"min_m": 0.5, "p10_m": 1.0, "mean_m": 3.0},
            "flow_accumulation": {"stream_cells": 20, "max_cells": 500.0},
            "hotspots": [{"lon": 18.0, "lat": 40.0, "twi": 10.0}],
        },
    }
    hydro = {
        "rain": {"recent_7d_mm": 60.0},
        "soil_moisture": {"recent_7d_mean": 0.40},
    }
    pack = build_water_runoff_pack(
        dem, hydro, forecast_rain_mm=35.0, forecast_rain_7d_mm=55.0, ndwi=0.1
    )
    assert pack["predictive"]["amc"] == "III"
    assert pack["predictive"]["runoff_mm"] > 0
    assert pack["correlation"]["severity"] >= 3
