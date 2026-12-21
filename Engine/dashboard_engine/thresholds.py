"""Analytical screening thresholds — documented hypotheses to validate with domain experts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any


@dataclass(frozen=True, slots=True)
class ScreeningThresholds:
    """Hypothesis set (aligns with HTML prototype TH where applicable).

    These are NOT certified civil-protection thresholds.
    """

    # Vegetation / fire
    ndvi_low: float = 0.25
    ndvi_stress: float = 0.30
    ndvi_delta_drop: float = -0.15
    ndvi_zscore_low: float = -1.0
    vci_low: float = 35.0
    tmax_fire_c: float = 33.0
    wind_fire_kmh: float = 30.0
    rain_dry_mm: float = 1.0
    # FIRMS / KBDI / Fosberg (screening — non FWI EFFIS)
    firms_frp_high: float = 50.0
    kbdi_high: float = 400.0
    kbdi_very_high: float = 600.0
    fosberg_high: float = 30.0
    fosberg_very_high: float = 50.0

    # Water / flood
    ndwi_wet: float = -0.05
    rain_flood_mm: float = 15.0
    rain_flood_high_mm: float = 30.0

    # Burn / chlorophyll / EGMS / meteo
    nbr_burn: float = 0.10
    # CMEMS Chl-a (mg m^-3) — Med oligotrofico tipico <0.5; bloom costiero tipicamente ≥1–2
    chl_high_mg_m3: float = 1.0
    chl_bloom_mg_m3: float = 2.5
    chl_forecast_rise_mg_m3: float = 0.4
    tmax_chl_c: float = 24.0
    wave_chl_calm_m: float = 0.8
    # Legacy NDCI threshold retained for override compatibility (unused by CMEMS path)
    ndci_high: float = 0.05
    egms_media_mm_y: float = -3.0
    egms_alta_mm_y: float = -8.0
    # Hydro load for EGMS×rain correlation (mm / soil m3/m3)
    egms_rain_7d_mm: float = 25.0
    egms_rain_30d_mm: float = 80.0
    egms_rain_day_mm: float = 40.0
    egms_forecast_rain_mm: float = 15.0
    egms_soil_wet: float = 0.35
    wind_strong_kmh: float = 50.0
    wave_high_m: float = 2.0

    # DEM hydrology / runoff (TWI HAND SCS-CN)
    pit_depth_m: float = 1.0
    acc_cells: float = 200.0
    max_pits: int = 60
    pit_media_m: float = 2.0
    pit_alta_m: float = 4.0
    twi_high: float = 8.0
    hand_low_m: float = 2.0
    scs_runoff_media_mm: float = 10.0
    scs_runoff_alta_mm: float = 25.0

    # Validation status
    status: str = "hypothesis"
    version: str = "2026.12.1"


_DEFAULT = ScreeningThresholds()


def get_thresholds(overrides: dict[str, Any] | None = None) -> ScreeningThresholds:
    if not overrides:
        return _DEFAULT
    allowed = {f.name for f in fields(ScreeningThresholds)} - {"status", "version"}
    clean = {k: v for k, v in overrides.items() if k in allowed}
    base = asdict(_DEFAULT)
    base.update(clean)
    base["status"] = "hypothesis"
    base["version"] = _DEFAULT.version
    return ScreeningThresholds(**base)


def thresholds_public_dict(th: ScreeningThresholds | None = None) -> dict[str, Any]:
    t = th or _DEFAULT
    d = asdict(t)
    d["disclaimer"] = (
        "Soglie di screening da validare con enti/competenza scientifica; "
        "non sostituiscono normative di protezione civile."
    )
    return d
