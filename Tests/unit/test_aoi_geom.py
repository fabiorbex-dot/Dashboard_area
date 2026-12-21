from dashboard_engine.aoi_geom import approx_area_km2, bbox, centroid, ring_from_aoi


def test_centroid_and_bbox_from_polygon() -> None:
    aoi = {
        "kind": "polygon",
        "polygon": {
            "coordinates": [
                [18.0, 40.0],
                [18.2, 40.0],
                [18.2, 40.2],
                [18.0, 40.2],
                [18.0, 40.0],
            ]
        },
    }
    ring = ring_from_aoi(aoi)
    lon, lat = centroid(ring)
    assert 18.09 < lon < 18.11
    assert 40.09 < lat < 40.11
    bb = bbox(ring, pad_deg=0)
    assert bb[0] == 18.0 and bb[2] == 18.2
    assert approx_area_km2(ring) > 0
