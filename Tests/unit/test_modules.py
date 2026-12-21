from dashboard_engine.modules import resolve_enabled_modules


def test_default_all_modules() -> None:
    assert "fire" in resolve_enabled_modules({})
    assert "coast" in resolve_enabled_modules({})
    assert "runoff" in resolve_enabled_modules({})
    assert "runoff" in resolve_enabled_modules({"modules": None})


def test_subset_modules() -> None:
    enabled = resolve_enabled_modules({"modules": ["fire", "ndwi", "unknown"]})
    assert enabled == frozenset({"fire", "ndwi"})


def test_marine_alias_to_coast() -> None:
    enabled = resolve_enabled_modules({"modules": ["marine"]})
    assert enabled == frozenset({"coast"})


def test_dem_alias_to_runoff() -> None:
    enabled = resolve_enabled_modules({"modules": ["dem"]})
    assert enabled == frozenset({"runoff"})
