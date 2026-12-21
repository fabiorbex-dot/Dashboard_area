"""Layer provenance, naming, and analysis-ready gate."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from dashboard_engine.provenance.meta import LayerMeta, maturity_badge
from dashboard_engine.provenance.naming import (
    assert_qualified_layer_stem,
    build_layer_filename,
    suggest_layer_id,
)
from dashboard_engine.provenance.raster_gate import is_analysis_ready
from dashboard_engine.provenance.sidecar import load_layer_meta, write_layer_meta


def test_layer_meta_rejects_bare_fwi() -> None:
    with pytest.raises(ValueError, match="fwi"):
        LayerMeta(
            layer="fwi",
            tipo="proxy",
            fonte="Open-Meteo",
            data_riferimento=date(2026, 12, 4),
            crs="EPSG:4326",
            unita="adimensionale",
        )


def test_layer_meta_accepts_proxy_hotspot() -> None:
    m = LayerMeta(
        layer="fire_hotspot_proxy_modis",
        tipo="proxy",
        fonte="Planetary Computer MODIS 14A2",
        data_riferimento=date(2026, 12, 4),
        crs="EPSG:4326",
        unita="segnale_binario",
    )
    assert m.tipo == "proxy"
    assert maturity_badge(m.tipo) == "Screening (proxy)"
    assert maturity_badge("ufficiale") == "Dato ufficiale"


def test_naming_requires_qualifier() -> None:
    with pytest.raises(ValueError):
        assert_qualified_layer_stem("ndvi")
    assert_qualified_layer_stem("ndvi_proxy_s2")
    name = build_layer_filename(
        "fire_hotspot_proxy_modis",
        ref=date(2026, 12, 4),
        ext=".tif",
    )
    assert name == "fire_hotspot_proxy_modis_20261204.tif"
    assert "preview_" in build_layer_filename(
        "ndvi_proxy_s2",
        ref=date(2026, 12, 4),
        ext="png",
        tipo="preview",
    )


def test_suggest_renames_non_official_fwi() -> None:
    lid = suggest_layer_id("fwi", tipo="proxy", place="brindisi")
    assert lid.startswith("fire_hotspot_proxy")
    assert "brindisi" in lid


def test_sidecar_roundtrip(tmp_path: Path) -> None:
    raster = tmp_path / "dem_proxy_tinitaly_20261204.tif"
    raster.write_bytes(b"II*\x00fake")
    meta = LayerMeta(
        layer="dem_proxy_tinitaly",
        tipo="proxy",
        fonte="Tinitaly file",
        data_riferimento=date(2026, 12, 4),
        crs="N/A",
        unita="m",
    )
    write_layer_meta(raster, meta)
    loaded = load_layer_meta(raster)
    assert loaded is not None
    assert loaded.layer == "dem_proxy_tinitaly"
    assert loaded.tipo == "proxy"


def test_is_analysis_ready_rejects_png(tmp_path: Path) -> None:
    p = tmp_path / "preview_x.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n")
    assert is_analysis_ready(p) is False


def test_is_analysis_ready_float_geotiff(tmp_path: Path) -> None:
    path = tmp_path / "dem_proxy_x.tif"
    path.write_bytes(b"II*\x00")
    mock_src = MagicMock()
    mock_src.crs = "EPSG:32633"
    mock_src.count = 1
    mock_src.dtypes = ["float32"]
    mock_src.nodata = -9999.0
    mock_src.__enter__.return_value = mock_src
    mock_src.__exit__.return_value = False

    with patch("rasterio.open", return_value=mock_src):
        assert is_analysis_ready(path) is True


def test_is_analysis_ready_rejects_uint8(tmp_path: Path) -> None:
    path = tmp_path / "preview_rgb.tif"
    path.write_bytes(b"II*\x00")
    mock_src = MagicMock()
    mock_src.crs = "EPSG:32633"
    mock_src.count = 3
    mock_src.dtypes = ["uint8"]
    mock_src.nodata = 0
    mock_src.__enter__.return_value = mock_src
    mock_src.__exit__.return_value = False

    with patch("rasterio.open", return_value=mock_src):
        assert is_analysis_ready(path) is False


@pytest.mark.asyncio
async def test_offline_context_has_provenance() -> None:
    from app.core.config import get_settings
    from dashboard_engine.connectors.build_context import build_analysis_context

    os.environ["USE_LIVE_CONNECTORS"] = "false"
    get_settings.cache_clear()
    try:
        ring = [[18.0, 40.0], [18.1, 40.0], [18.1, 40.1], [18.0, 40.1], [18.0, 40.0]]
        ctx = await build_analysis_context(
            {"kind": "polygon", "polygon": {"coordinates": ring}}
        )
        assert ctx["data_maturity_badge"] in {
            "Screening (proxy)",
            "Misto (ufficiale + screening)",
            "Dato ufficiale",
        }
        assert ctx["layers_provenance"]
        assert any("fire_hotspot_ufficiale_firms" in r["layer"] for r in ctx["layers_provenance"])
        assert any("fire_weather_proxy" in r["layer"] for r in ctx["layers_provenance"])
        assert any("egms_ufficiale" in r["layer"] for r in ctx["layers_provenance"])
        assert any("rain_era5" in r["layer"] for r in ctx["layers_provenance"])
    finally:
        get_settings.cache_clear()
