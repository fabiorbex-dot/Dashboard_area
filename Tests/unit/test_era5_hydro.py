from dashboard_engine.connectors.era5_hydro import offline_era5_hydro_stub


def test_offline_era5_hydro_stub() -> None:
    stub = offline_era5_hydro_stub(lon=18.0, lat=40.0)
    assert stub["product"] == "rain_era5_proxy_open_meteo"
    assert stub["rain"]["recent_7d_mm"] is not None
    assert stub["soil_moisture"]["mean"] is not None
