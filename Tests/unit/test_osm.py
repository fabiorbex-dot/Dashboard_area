from dashboard_engine.connectors.osm import basemap_config


def test_osm_basemap() -> None:
    cfg = basemap_config([18.0, 40.0, 18.2, 40.2])
    assert "tile.openstreetmap.org" in cfg["tile_url"]
    assert cfg["usage"] == "basemap-only"
