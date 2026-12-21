from dashboard_engine.fusion import fuse_evidence


def test_fire_screening_triggers() -> None:
    points = fuse_evidence(
        {
            "ndvi": 0.1,
            "tmax_c": 35,
            "wind_kmh": 40,
            "rain_mm": 0,
            "lon": 18.03,
            "lat": 40.18,
        }
    )
    assert any(p.module == "fire" for p in points)


def test_no_false_fire_when_raining() -> None:
    points = fuse_evidence(
        {
            "ndvi": 0.1,
            "tmax_c": 35,
            "wind_kmh": 40,
            "rain_mm": 5,
            "lon": 18.03,
            "lat": 40.18,
        }
    )
    assert not any(p.module == "fire" for p in points)


def test_egms_and_chl_signals() -> None:
    points = fuse_evidence(
        {
            "lon": 18.03,
            "lat": 40.18,
            "egms_velocity": -5.0,
            "chl_a_mg_m3": 1.4,
            "chl_a_forecast_mg_m3": 2.0,
            "chl": {"source": "cmems", "product": "chl_a_ufficiale_cmems"},
            "rain_mm": 0,
            "wind_kmh": 10,
            "tmax_c": 26,
            "marine": {"wave_height_m": 0.4},
            "modules": ["egms", "chl"],
        }
    )
    assert any(p.module == "egms" for p in points)
    assert any(p.module == "chl" for p in points)
