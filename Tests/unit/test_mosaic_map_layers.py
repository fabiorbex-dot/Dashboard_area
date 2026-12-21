"""Mosaic searchid lands on map_layers for full-AOI tile coverage."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from dashboard_engine.connectors.build_context import _build_map_layers
from dashboard_engine.connectors.stac import register_s2_mosaic


def test_build_map_layers_includes_mosaic_search_id() -> None:
    layers = _build_map_layers(
        bbox=[15.0, 40.0, 16.5, 42.0],
        stac={"latest_id": "S2A_MSIL2A_FAKE"},
        mosaic_search_id="pc1.test.search",
    )
    for key in ("ndvi", "ndwi", "nbr", "mndwi"):
        assert layers[key]["mosaic_search_id"] == "pc1.test.search"
        assert layers[key]["item_id"] == "S2A_MSIL2A_FAKE"
        assert layers[key]["tipo"] == "preview"
        assert "mosaic" in (layers[key].get("fonte") or "").lower()
    # Full AOI bbox kept when mosaic is present
    assert layers["ndvi"]["bbox"] == [15.0, 40.0, 16.5, 42.0]


def test_build_map_layers_without_mosaic_keeps_item_only() -> None:
    layers = _build_map_layers(
        bbox=[18.0, 40.0, 18.2, 40.2],
        stac={"latest_id": "S2A_ONLY"},
        ring=[[18.0, 40.0], [18.1, 40.0], [18.1, 40.1], [18.0, 40.1], [18.0, 40.0]],
        mosaic_search_id=None,
    )
    assert layers["ndvi"]["mosaic_search_id"] is None
    assert layers["ndvi"]["item_id"] == "S2A_ONLY"
    assert layers["ndvi"]["bbox"][0] == pytest.approx(18.0)


@pytest.mark.asyncio
async def test_register_s2_mosaic_returns_searchid() -> None:
    with patch(
        "dashboard_engine.connectors.stac.safe_post_json",
        new=AsyncMock(return_value={"searchid": "pc1.abc.def"}),
    ):
        sid = await register_s2_mosaic([15.0, 41.0, 16.0, 42.0])
    assert sid == "pc1.abc.def"


@pytest.mark.asyncio
async def test_register_s2_mosaic_none_on_failure() -> None:
    with patch(
        "dashboard_engine.connectors.stac.safe_post_json",
        new=AsyncMock(side_effect=RuntimeError("upstream")),
    ):
        sid = await register_s2_mosaic([15.0, 41.0, 16.0, 42.0])
    assert sid is None
