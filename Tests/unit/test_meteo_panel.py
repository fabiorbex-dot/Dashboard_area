from dashboard_engine.connectors.meteo import merge_daily_rows, year_highlights


def test_merge_prefers_later_non_null() -> None:
    archive = [{"t": "2026-12-01", "temperature_2m_max": 10.0, "precipitation_sum": 1.0}]
    forecast = [{"t": "2026-12-01", "temperature_2m_max": 12.0, "precipitation_sum": None}]
    merged = merge_daily_rows(archive, forecast)
    assert merged[0]["temperature_2m_max"] == 12.0
    assert merged[0]["precipitation_sum"] == 1.0


def test_year_highlights_match_html_rules() -> None:
    days = [
        {
            "t": "2026-01-01",
            "temperature_2m_max": 10,
            "temperature_2m_min": -1.5,
            "precipitation_sum": 0,
            "wind_gusts_10m_max": 20,
            "wind_direction_10m_dominant": 0,
        },
        {
            "t": "2026-03-17",
            "temperature_2m_max": 18,
            "temperature_2m_min": 8,
            "precipitation_sum": 32.0,
            "wind_gusts_10m_max": 30,
            "wind_direction_10m_dominant": 90,
        },
        {
            "t": "2026-08-29",
            "temperature_2m_max": 40.8,
            "temperature_2m_min": 22,
            "precipitation_sum": 0,
            "wind_gusts_10m_max": 84,
            "wind_direction_10m_dominant": 180,
        },
        {
            "t": "2026-08-30",
            "temperature_2m_max": 36,
            "temperature_2m_min": 20,
            "precipitation_sum": 0,
            "wind_gusts_10m_max": 10,
            "wind_direction_10m_dominant": 45,
        },
    ]
    hi = year_highlights(days)
    assert hi["hottest"]["c"] == 40.8
    assert hi["hottest"]["t"] == "2026-08-29"
    assert hi["coldest"]["c"] == -1.5
    assert hi["wettest"]["mm"] == 32.0
    assert hi["max_gust"]["kmh"] == 84.0
    assert hi["hot_days_35c"] == 2
    assert hi["gust_days_60"] == 1
    assert hi["rainy_days"] == 1
    assert hi["rain_total_mm"] == 32
    assert hi["dry_spell_days"] == 2
    assert hi["dry_spell_end"] == "2026-08-30"
