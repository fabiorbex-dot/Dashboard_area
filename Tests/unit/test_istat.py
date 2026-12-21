from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import get_settings
from dashboard_engine.aoi_geom import approx_area_km2
from dashboard_engine.connectors import istat as istat_mod
from dashboard_engine.connectors.istat import resolve_istat_aoi


@pytest.fixture
def istat_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "storage"
    root.mkdir()
    monkeypatch.setenv("STORAGE_ROOT", str(root))
    get_settings.cache_clear()
    yield root
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_resolve_nardo_official_boundary(istat_storage: Path) -> None:
    data = await resolve_istat_aoi("075052")
    assert data["name"] == "Nardò"
    assert data["tipo"] == "ufficiale"
    assert data["level"] == "comune"
    assert data["ring"][0] == data["ring"][-1]
    assert len(data["ring"]) >= 100
    area = approx_area_km2(data["ring"])
    assert 160 <= area <= 220
    assert "ISTAT" in (data.get("fonte") or "")
    # First call seeds local cache
    cached = istat_storage / "reference" / "istat" / "075052.geojson"
    assert cached.is_file()


@pytest.mark.asyncio
async def test_second_call_uses_local_cache_only(istat_storage: Path) -> None:
    first = await resolve_istat_aoi("075052")
    assert first["source"] in {"istat-packaged-geojson", "istat-catalog-ufficiale"}
    cached = istat_storage / "reference" / "istat" / "075052.geojson"
    assert cached.is_file()

    with patch.object(istat_mod, "_fetch_live", new=AsyncMock()) as live:
        with patch.object(istat_mod, "load_catalog", side_effect=AssertionError("no catalog")):
            second = await resolve_istat_aoi("075052")
    live.assert_not_awaited()
    assert second["source"] == "istat-local-cache"
    assert second["name"] == "Nardò"
    assert len(second["ring"]) == len(first["ring"])


@pytest.mark.asyncio
async def test_resolve_gallipoli_correct_code(istat_storage: Path) -> None:
    data = await resolve_istat_aoi("075031")
    assert data["name"] == "Gallipoli"
    assert data["tipo"] == "ufficiale"
    assert len(data["rings"]) >= 1
    assert sum(approx_area_km2(r) for r in data["rings"]) < 60
    assert (istat_storage / "reference" / "istat" / "075031.geojson").is_file()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "code,name_substr,min_area",
    [
        ("272", "Bari", 3000),
        ("110", "Barletta", 1000),
        ("74", "Brindisi", 1500),
        ("71", "Foggia", 6000),
        ("75", "Lecce", 2000),
        ("73", "Taranto", 2000),
    ],
)
async def test_resolve_puglia_provinces(
    istat_storage: Path, code: str, name_substr: str, min_area: float
) -> None:
    data = await resolve_istat_aoi(code)
    assert data["level"] == "provincia"
    assert data["tipo"] == "ufficiale"
    assert name_substr.lower() in (data.get("name") or "").lower()
    area = sum(approx_area_km2(r) for r in data["rings"])
    assert area >= min_area
    assert (istat_storage / "reference" / "istat" / f"{code}.geojson").is_file()


@pytest.mark.asyncio
async def test_live_fetch_persists_then_reuses(istat_storage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USE_LIVE_CONNECTORS", "true")
    get_settings.cache_clear()

    fake = {
        "type": "Feature",
        "properties": {
            "comune": "FakeTown",
            "pro_com": 999999,
            "pro_com_t": "999999",
            "sigla": "XX",
            "den_reg": "Test",
        },
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [18.0, 40.0],
                    [18.1, 40.0],
                    [18.1, 40.1],
                    [18.0, 40.1],
                    [18.0, 40.0],
                ]
            ],
        },
    }
    with patch.object(istat_mod, "_fetch_live", new=AsyncMock(return_value=fake)) as live:
        first = await resolve_istat_aoi("999999")
        assert first["source"] == "istat-live-api"
        assert first["name"] == "FakeTown"
        live.assert_awaited_once()

    path = istat_storage / "reference" / "istat" / "999999.geojson"
    assert path.is_file()

    with patch.object(istat_mod, "_fetch_live", new=AsyncMock()) as live2:
        second = await resolve_istat_aoi("999999")
    live2.assert_not_awaited()
    assert second["source"] == "istat-local-cache"
    assert second["name"] == "FakeTown"


@pytest.mark.asyncio
async def test_unknown_code_without_cache(istat_storage: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USE_LIVE_CONNECTORS", "false")
    get_settings.cache_clear()
    with pytest.raises(ValueError):
        await resolve_istat_aoi("999999")
