from dashboard_engine.connectors.dem import _HYDRO_MAX_PX, _hydro_grid_size
from dashboard_engine.hydrology import HydroThresholds, analyze_dem_grid


def test_hydro_grid_cap_matches_html() -> None:
    assert _HYDRO_MAX_PX == 1100
    # Small AOI (~3 km): uncapped ~30 m cells stay under 1100.
    w, h = _hydro_grid_size([18.00, 40.15, 18.03, 40.18], max_px=_HYDRO_MAX_PX)
    assert max(w, h) <= 1100
    assert min(w, h) >= 32
    # Large province bbox must hit the HTML cap.
    w2, h2 = _hydro_grid_size([15.0, 39.5, 18.5, 42.0], max_px=_HYDRO_MAX_PX)
    assert max(w2, h2) == 1100


def test_pit_detected_in_bowl() -> None:
    # 5x5 flat 10m with center depression 5m
    w = h = 5
    elev: list[float | None] = []
    for y in range(h):
        for x in range(w):
            if x == 2 and y == 2:
                elev.append(5.0)
            elif abs(x - 2) <= 1 and abs(y - 2) <= 1:
                elev.append(7.0)
            else:
                elev.append(10.0)
    bbox = [18.0, 40.0, 18.1, 40.1]
    out = analyze_dem_grid(
        elev,
        width=w,
        height=h,
        bbox=bbox,
        thresholds=HydroThresholds(pit_depth_m=1.0, accumulation_cells=2.0, max_pits=10),
    )
    assert out["pit_count"] >= 1
    assert out["dem_pits"][0]["depth"] >= 1.0
    assert isinstance(out.get("flow_lines"), list)
    assert isinstance(out.get("contours"), list)
    assert out.get("hydro_overlay_png") is None or str(
        out.get("hydro_overlay_png")
    ).startswith("data:image/png;base64,")
    assert out.get("hydro_overlay_bounds") is None or len(
        out.get("hydro_overlay_bounds") or []
    ) == 2
