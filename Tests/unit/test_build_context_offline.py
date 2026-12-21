import pytest

from dashboard_engine.aoi_geom import approx_area_km2
from dashboard_engine.connectors.build_context import build_analysis_context


@pytest.mark.asyncio
async def test_offline_istat_nardo_uses_official_boundary() -> None:
    ctx = await build_analysis_context({"kind": "istat", "istat_code": "075052"})
    assert ctx["istat"]["tipo"] == "ufficiale"
    assert ctx["istat"]["name"] == "Nardò"
    assert len(ctx["aoi_ring"]) >= 100
    assert 160 <= approx_area_km2(ctx["aoi_ring"]) <= 220
    assert any(
        layer.get("layer") == "confine_comune_ufficiale_istat"
        for layer in ctx.get("layers_provenance") or []
    )


@pytest.mark.asyncio
async def test_offline_context_is_deterministic() -> None:
    ctx = await build_analysis_context(
        {
            "kind": "polygon",
            "polygon": {
                "coordinates": [
                    [18.0, 40.0],
                    [18.1, 40.0],
                    [18.1, 40.1],
                    [18.0, 40.1],
                    [18.0, 40.0],
                ]
            },
        }
    )
    assert ctx["live"] is False
    assert "ndvi" in ctx
    assert "vci" in ctx
    assert "cdi" in ctx
    assert isinstance(ctx.get("aoi_ring"), list) and len(ctx["aoi_ring"]) >= 4
    assert all(len(p) == 2 for p in ctx["aoi_ring"])
    assert isinstance(ctx.get("aoi_rings"), list) and len(ctx["aoi_rings"]) >= 1
    assert isinstance(ctx.get("map_layers"), dict)
    for key in ("ndvi", "ndwi", "nbr", "mndwi"):
        assert key in ctx["map_layers"]
        assert ctx["map_layers"][key].get("tipo") == "preview"
        assert "bbox" in ctx["map_layers"][key]
    assert ctx["cdi"]["product"] == "cdi_ufficiale_edo"
    assert "chl" in ctx
    assert ctx["chl"]["product"] == "chl_a_ufficiale_cmems"
    assert ctx["chl_a_mg_m3"] is not None
    assert "tmax_c" in ctx
    assert ctx["sources"]["meteo"] == "offline"
    assert ctx["sources"]["cdi"] == "edo-cems-offline"
    assert ctx["sources"]["chl"] == "cmems-offline"
    assert "meteo_history" in ctx
    assert "era5_hydro" in ctx
    assert "ground_motion" in ctx
    assert ctx["ground_motion"]["monitoring"]["active"] is True
    assert "coast" in ctx
    assert ctx["coast"]["product"] == "coastal_erosion_proxy_mndwi_marine"
    assert "marine" in ctx
    assert ctx["marine"].get("from_coast") is True
    assert ctx.get("mndwi") is not None
    assert "runoff" in ctx
    assert ctx["runoff"]["product"] == "water_runoff_proxy_dem_scs_cn"
    assert ctx["runoff"]["monitoring"]["twi"]["max"] is not None
    assert ctx["runoff"]["predictive"]["runoff_mm"] is not None
    assert "osm" in ctx
    assert ctx["nbr"] is not None
    assert any(
        layer.get("layer") == "cdi_ufficiale_edo"
        for layer in ctx.get("layers_provenance") or []
    )
    assert any(
        layer.get("layer") == "egms_ufficiale_clms_upload"
        for layer in ctx.get("layers_provenance") or []
    )
    assert any(
        layer.get("layer") == "rain_era5_proxy_open_meteo"
        for layer in ctx.get("layers_provenance") or []
    )
    assert any(
        layer.get("layer") == "shoreline_proxy_mndwi_s2"
        for layer in ctx.get("layers_provenance") or []
    )
    assert any(
        layer.get("layer") == "marine_rough_sea_proxy_open_meteo"
        for layer in ctx.get("layers_provenance") or []
    )
    assert any(
        layer.get("layer") == "terrain_hydro_proxy_dem"
        for layer in ctx.get("layers_provenance") or []
    )
    assert any(
        layer.get("layer") == "runoff_proxy_scs_cn_era5_open_meteo"
        for layer in ctx.get("layers_provenance") or []
    )
