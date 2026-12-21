"""Modular analysis — user-selectable screening modules."""

from __future__ import annotations

from typing import Any

# Canonical module ids (match EvidencePoint.module where possible)
ALL_MODULES: tuple[str, ...] = (
    "fire",
    "cdi",
    "ndvi",
    "ndvi_delta",
    "vci",
    "ndwi",
    "nbr",
    "chl",
    "egms",
    "runoff",
    "meteo",
    "coast",
    "meteo_history",
)

DEFAULT_MODULES: tuple[str, ...] = ALL_MODULES


def resolve_enabled_modules(aoi_or_options: dict[str, Any] | None) -> frozenset[str]:
    """Enable modules from AOI `modules` list; unknown ids ignored; empty → all."""
    if not aoi_or_options:
        return frozenset(DEFAULT_MODULES)
    raw = aoi_or_options.get("modules")
    if raw is None:
        return frozenset(DEFAULT_MODULES)
    if not isinstance(raw, list) or not raw:
        return frozenset(DEFAULT_MODULES)
    enabled: set[str] = set()
    for m in raw:
        mid = str(m).strip().lower()
        if mid == "ndci":
            mid = "chl"  # ex-NDCI → CMEMS Chl-a
        if mid == "marine":
            mid = "coast"  # ex-moto ondoso → erosione costiera MNDWI×mare
        if mid == "dem":
            mid = "runoff"  # ex-depressioni DEM → deflusso/accumuli TWI×SCS-CN
        if mid in ALL_MODULES:
            enabled.add(mid)
    return frozenset(enabled) if enabled else frozenset(DEFAULT_MODULES)


def modules_catalog() -> list[dict[str, str]]:
    descriptions = {
        "fire": "Incendi in corso — FIRMS VIIRS/MODIS (monitoraggio) + KBDI/Fosberg (predittivo); non FWI EFFIS",
        "cdi": "CDI EDO/CEMS ufficiale — siccità agricola predittiva (SPI×SMA×FAPAR)",
        "ndvi": "Monitoraggio NDVI (proxy S2; screening)",
        "ndvi_delta": "dNDVI — variazione NDVI storico (proxy S2)",
        "vci": "VCI / z-score anomalia vegetazione (proxy S2)",
        "ndwi": "Acqua / allagamento",
        "nbr": "Aree incendiate EFFIS (storico ufficiale) x meteo; NBR S2 come proxy residuo",
        "chl": "Clorofilla acque CMEMS (Ocean Colour L3/L4 + Med MFC BGC forecast) x meteo/onde",
        "egms": "Spostamento terreno — EGMS (monitoraggio) × pioggia ERA5/Open-Meteo (predittivo)",
        "runoff": (
            "Deflusso e accumuli — TWI/HAND/flow/depressioni (monitoraggio DEM) "
            "× SCS-CN con pioggia ERA5-Land/Open-Meteo (predittivo)"
        ),
        "meteo": "Vento intenso",
        "coast": (
            "Erosione costiera — linea costa MNDWI CoastSat-like (monitoraggio proxy) "
            "× mare mosso Open-Meteo (predittivo)"
        ),
        "meteo_history": "Anomalia pioggia vs storico",
    }
    return [{"id": m, "description": descriptions[m]} for m in ALL_MODULES]
