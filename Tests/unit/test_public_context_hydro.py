"""Public job context must expose DEM hydro map layers for MapView."""

from workers.processor import _public_context


def test_public_context_keeps_hydro_map_fields() -> None:
    ctx = {
        "lon": 18.0,
        "lat": 40.0,
        "flow_lines": [[[18.0, 40.1], [18.01, 40.0]]],
        "contours": [{"elev": 25, "major": True, "segments": [[[18.0, 40.0], [18.1, 40.0]]]}],
        "hydro_overlay_png": "data:image/png;base64,abc",
        "hydro_overlay_bounds": [[40.0, 18.0], [40.1, 18.1]],
        "hydro_bbox": [18.0, 40.0, 18.1, 40.1],
        "hydro_grid": {"width": 64, "height": 64},
        "dem_pits": [{"lon": 18.0, "lat": 40.0, "depth": 2.0}],
        "dem": {"hydro": {"twi": {"max": 9.0}}},
        "runoff": {"monitoring": {"twi": {"max": 9.0}}},
        "secret_token": "should-not-leak",
    }
    pub = _public_context(ctx)
    assert pub["flow_lines"]
    assert pub["contours"]
    assert pub["hydro_overlay_png"].startswith("data:image/png")
    assert pub["hydro_overlay_bounds"]
    assert pub["hydro_bbox"] == [18.0, 40.0, 18.1, 40.1]
    assert pub["hydro_grid"]["width"] == 64
    assert pub["dem_pits"]
    assert "dem" in pub
    assert "secret_token" not in pub
