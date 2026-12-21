"""Local pins: isoipse/hydro once, satellite scenes until a newer useful one."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from dashboard_engine.connectors.dem import _HYDRO_CACHE_ALGO, fetch_dem_summary
from dashboard_engine.connectors.reference_store import load_json, save_json
from dashboard_engine.connectors.scene_pin import SCENE_ALGO, ensure_s2


@pytest.mark.asyncio
async def test_s2_pin_reused_until_newer_scene(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    bbox = [17.9, 40.1, 18.1, 40.3]
    save_json(
        "scenes",
        "075052",
        {
            "s2": {
                "algo": SCENE_ALGO,
                "item_id": "S2_OLD",
                "datetime": "2026-11-01T10:00:00Z",
                "cloud": 8,
                "hist_ids": ["S2_OLD"],
                "mosaic_search_id": "mosaic-old",
                "scalars": {"ndvi": 0.4, "ndwi": -0.1, "nbr": 0.2},
            }
        },
    )
    # Probe returns only the same scene → keep pin, do not re-register.
    with (
        patch(
            "dashboard_engine.connectors.scene_pin.stac_search",
            new=AsyncMock(
                return_value=[
                    {
                        "id": "S2_OLD",
                        "properties": {"datetime": "2026-11-01T10:00:00Z", "eo:cloud_cover": 8},
                    }
                ]
            ),
        ) as search,
        patch(
            "dashboard_engine.connectors.scene_pin.register_s2_mosaic",
            new=AsyncMock(return_value="mosaic-new"),
        ) as mosaic,
    ):
        pin = await ensure_s2("075052", bbox)
    assert pin is not None
    assert pin["reused"] is True
    assert pin["item_id"] == "S2_OLD"
    assert pin["mosaic_search_id"] == "mosaic-old"
    assert search.await_count == 1
    mosaic.assert_not_awaited()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_s2_pin_refreshes_when_newer_clear_scene(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    save_json(
        "scenes",
        "075052",
        {
            "s2": {
                "algo": SCENE_ALGO,
                "item_id": "S2_OLD",
                "datetime": "2026-11-01T10:00:00Z",
                "mosaic_search_id": "mosaic-old",
                "scalars": {"ndvi": 0.1},
            }
        },
    )

    async def _search(**kwargs):
        dt = kwargs.get("datetime_range") or ""
        if dt.startswith("2026-11-01"):
            return [
                {
                    "id": "S2_NEW",
                    "properties": {"datetime": "2026-12-10T10:00:00Z", "eo:cloud_cover": 5},
                }
            ]
        if "365" in dt or kwargs.get("limit") == 16:
            return [
                {
                    "id": "S2_NEW",
                    "properties": {"datetime": "2026-12-10T10:00:00Z", "eo:cloud_cover": 5},
                }
            ]
        return [
            {
                "id": "S2_NEW",
                "properties": {"datetime": "2026-12-10T10:00:00Z", "eo:cloud_cover": 5},
            }
        ]

    with (
        patch(
            "dashboard_engine.connectors.scene_pin.stac_search",
            new=AsyncMock(side_effect=_search),
        ),
        patch(
            "dashboard_engine.connectors.scene_pin.register_s2_mosaic",
            new=AsyncMock(return_value="mosaic-new"),
        ) as mosaic,
    ):
        pin = await ensure_s2("075052", [17.9, 40.1, 18.1, 40.3])
    assert pin is not None
    assert pin["reused"] is False
    assert pin["item_id"] == "S2_NEW"
    assert pin["mosaic_search_id"] == "mosaic-new"
    assert pin.get("scalars") == {}
    mosaic.assert_awaited()
    stored = load_json("scenes", "075052")
    assert stored["s2"]["item_id"] == "S2_NEW"
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_hydro_cache_skips_dem_download(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    save_json(
        "hydro",
        "075052",
        {
            "algo": _HYDRO_CACHE_ALGO,
            "payload": {
                "source": "planetary-computer/cop-dem-glo-30",
                "contours": [{"elev": 25, "major": True, "segments": [[[18.0, 40.0], [18.1, 40.0]]]}],
                "flow_lines": [[[18.0, 40.1], [18.01, 40.0]]],
                "dem_pits": [{"lon": 18.0, "lat": 40.1, "depth": 2.0}],
                "hydro_overlay_png": "data:image/png;base64,aa",
                "hydro_grid": {"width": 100, "height": 80},
            },
        },
    )
    with patch(
        "dashboard_engine.connectors.dem.stac_search",
        new=AsyncMock(side_effect=AssertionError("DEM STAC should not run")),
    ):
        out = await fetch_dem_summary([17.9, 40.1, 18.1, 40.3], cache_key="075052")
    assert out["contours"][0]["elev"] == 25
    assert out["hydro_overlay_png"].startswith("data:image/png")
    get_settings.cache_clear()
