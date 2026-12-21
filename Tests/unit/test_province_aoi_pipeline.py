"""Province Puglia AOI: context + fusion smoke (offline connectors)."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("SECRET_KEY", "test-secret-key-32-characters-min!")
os.environ["USE_LIVE_CONNECTORS"] = "false"

from app.core.config import get_settings
from dashboard_engine.connectors.build_context import build_analysis_context
from dashboard_engine.fusion import fuse_evidence

PROVINCES = [
    ("272", "Bari"),
    ("110", "Barletta"),
    ("74", "Brindisi"),
    ("71", "Foggia"),
    ("75", "Lecce"),
    ("73", "Taranto"),
]


@pytest.fixture(autouse=True)
def _offline_settings():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("code,name_part", PROVINCES)
async def test_province_offline_pipeline(code: str, name_part: str) -> None:
    ctx = await build_analysis_context({"kind": "istat", "istat_code": code})
    assert ctx["istat"]["tipo"] == "ufficiale"
    assert name_part.lower() in (ctx["istat"].get("name") or "").lower()
    assert ctx["area_km2"] and ctx["area_km2"] > 500
    assert isinstance(ctx.get("aoi_rings"), list) and ctx["aoi_rings"]
    for key in ("ndvi", "ndwi", "nbr", "tmax_c", "rain_mm", "bbox", "lon", "lat"):
        assert ctx.get(key) is not None, key
    layers = ctx.get("map_layers") or {}
    for lyr in ("ndvi", "ndwi", "nbr", "mndwi"):
        assert lyr in layers
        assert layers[lyr].get("tipo") == "preview"
    assert ctx.get("cdi")
    assert ctx.get("runoff") or ctx.get("water_runoff")
    evidence = fuse_evidence(ctx)
    assert evidence, "fusion should emit predictive/monitoring evidence"
    assert all(e.lon and e.lat for e in evidence)
