"""EFFIS Burnt Areas WFS parser + fusion with meteo."""

from __future__ import annotations

from dashboard_engine.connectors.effis_burnt import _parse_burnt_gml, offline_effis_burnt_stub
from dashboard_engine.fusion import fuse_evidence

_SAMPLE_GML = b"""<?xml version='1.0' encoding="UTF-8" ?>
<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs"
 xmlns:gml="http://www.opengis.net/gml"
 xmlns:ms="http://mapserver.gis.umn.edu/mapserver">
 <gml:featureMember>
  <ms:modis.ba.poly.2024>
   <gml:boundedBy><gml:Envelope><gml:lowerCorner>18.0 40.0</gml:lowerCorner>
   <gml:upperCorner>18.1 40.1</gml:upperCorner></gml:Envelope></gml:boundedBy>
   <ms:msGeometry><gml:Polygon><gml:exterior><gml:LinearRing>
   <gml:posList>18.05 40.05 18.06 40.05 18.06 40.06 18.05 40.06 18.05 40.05</gml:posList>
   </gml:LinearRing></gml:exterior></gml:Polygon></ms:msGeometry>
   <ms:id>231911</ms:id>
   <ms:FIREDATE>2024-06-20 10:49:00</ms:FIREDATE>
   <ms:COUNTRY>IT</ms:COUNTRY>
   <ms:PROVINCE>Taranto</ms:PROVINCE>
   <ms:COMMUNE>Maruggio</ms:COMMUNE>
   <ms:AREA_HA>55</ms:AREA_HA>
  </ms:modis.ba.poly.2024>
 </gml:featureMember>
</wfs:FeatureCollection>
"""


def test_parse_effis_gml_event() -> None:
    events = _parse_burnt_gml(_SAMPLE_GML, layer="modis.ba.poly.2024")
    assert len(events) == 1
    ev = events[0]
    assert ev["id"] == "231911"
    assert ev["country"] == "IT"
    assert ev["area_ha"] == 55.0
    assert ev["lon"] is not None and ev["lat"] is not None


def test_offline_stub() -> None:
    stub = offline_effis_burnt_stub(lon=18.0, lat=40.0)
    assert stub["product"] == "burnt_area_ufficiale_effis"
    assert stub["burn_product_available"] is False


def test_fusion_effis_burn_times_meteo() -> None:
    ctx = {
        "lon": 18.05,
        "lat": 40.05,
        "ndvi": 0.5,
        "rain_mm": 0.0,
        "tmax_c": 35.0,
        "wind_kmh": 40.0,
        "modules": ["nbr", "fire", "ndvi"],
        "burn": {
            "source": "effis-cems",
            "product": "burnt_area_ufficiale_effis",
            "count": 2,
            "area_ha_sum": 80.0,
            "events": [{"lon": 18.07, "lat": 40.06, "area_ha": 55}],
        },
        "fire_hotspots": {"hotspot_signal": False},
    }
    points = fuse_evidence(ctx)
    nbr_pts = [p for p in points if p.module == "nbr"]
    assert nbr_pts
    assert "EFFIS" in nbr_pts[0].summary
    assert nbr_pts[0].level in {"ALTA", "MEDIA", "BASSA"}
