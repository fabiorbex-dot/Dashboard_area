from dashboard_engine.connectors.egms import (
    correlate_ground_motion,
    offline_egms_stub,
    summarize_egms_csv,
)
from dashboard_engine.fusion import fuse_evidence


def test_egms_summary_in_bbox() -> None:
    csv_data = (
        b"latitude,longitude,mean_velocity\n"
        b"40.18,18.03,-4.2\n"
        b"40.19,18.04,-1.0\n"
        b"41.00,18.00,-9.0\n"
    )
    out = summarize_egms_csv(csv_data, bbox=[18.0, 40.1, 18.1, 40.25])
    assert out["points"] == 2
    assert out["mean_velocity_mm_y"] is not None
    assert out["min_velocity_mm_y"] == -4.2
    assert out["product"] == "egms_ufficiale_clms_upload"
    assert out["hotspots"]


def test_correlate_egms_rain_predictive() -> None:
    egms = offline_egms_stub(lon=18.03, lat=40.18)
    hydro = {
        "rain": {
            "recent_7d_mm": 40.0,
            "recent_30d_mm": 100.0,
            "max_day_mm": 28.0,
        },
        "soil_moisture": {"recent_7d_mean": 0.38},
    }
    gm = correlate_ground_motion(
        egms, hydro, forecast_rain_mm=20.0, forecast_rain_7d_mm=55.0
    )
    assert gm["monitoring"]["active"] is True
    assert gm["predictive"]["active"] is True
    assert gm["severity"] >= 3


def test_fusion_ground_motion_module() -> None:
    ctx = {
        "lon": 18.03,
        "lat": 40.18,
        "modules": ["egms"],
        "egms_velocity": -6.0,
        "ground_motion": {
            "severity": 4,
            "monitoring": {"active": True, "egms_mean_mm_y": -6.0},
            "predictive": {
                "active": True,
                "drivers": ["subsidenza_EGMS_forte", "forecast_pioggia"],
            },
            "hotspots": [{"lon": 18.04, "lat": 40.17, "velocity_mm_y": -9.0}],
        },
        "rain_mm": 20,
        "tmax_c": 18,
        "wind_kmh": 10,
    }
    points = fuse_evidence(ctx)
    egms_pts = [p for p in points if p.module == "egms"]
    assert egms_pts
    assert "Spostamento" in egms_pts[0].summary
    assert egms_pts[0].level == "ALTA"
