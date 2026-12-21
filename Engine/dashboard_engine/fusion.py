"""Modular fusion: indices x weather x DEM x history -> evidence points."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Literal

from dashboard_engine.modules import resolve_enabled_modules
from dashboard_engine.thresholds import ScreeningThresholds, get_thresholds, thresholds_public_dict

Level = Literal["BASSA", "MEDIA", "ALTA"]


@dataclass(frozen=True, slots=True)
class EvidencePoint:
    id: str
    lon: float
    lat: float
    level: Level
    module: str
    summary: str
    active: bool = True


def fuse_evidence(
    context: dict[str, Any],
    *,
    modules: frozenset[str] | None = None,
    thresholds: ScreeningThresholds | None = None,
) -> list[EvidencePoint]:
    th = thresholds or get_thresholds(
        (context.get("threshold_overrides") or None)
        if isinstance(context.get("threshold_overrides"), dict)
        else None
    )
    if modules is not None:
        enabled = modules
    elif context.get("enabled_modules"):
        enabled = frozenset(context["enabled_modules"])
    elif context.get("modules") is not None:
        enabled = resolve_enabled_modules({"modules": context.get("modules")})
    else:
        enabled = resolve_enabled_modules(context.get("aoi"))

    lon = float(context.get("lon", 0))
    lat = float(context.get("lat", 0))
    points: list[EvidencePoint] = []

    ndvi = context.get("ndvi")
    ndvi_delta = context.get("ndvi_delta")
    ndvi_z = context.get("ndvi_zscore")
    vci = context.get("vci")
    cdi = context.get("cdi") if isinstance(context.get("cdi"), dict) else {}
    ndwi = context.get("ndwi")
    nbr = context.get("nbr")
    chl = context.get("chl") if isinstance(context.get("chl"), dict) else {}
    chl_a = context.get("chl_a_mg_m3")
    if chl_a is None:
        chl_a = chl.get("chl_a_mg_m3")
    if chl_a is None:
        chl_a = context.get("ndci")  # compat ex-NDCI
    chl_fc = context.get("chl_a_forecast_mg_m3")
    if chl_fc is None:
        chl_fc = chl.get("chl_a_forecast_mg_m3")
    chl_official = str(chl.get("source") or "") in {"cmems", "cmems-offline"}
    rain = float(context.get("rain_mm") or 0)
    wind = float(context.get("wind_kmh") or 0)
    tmax = float(context.get("tmax_c") or 0)
    fire = context.get("fire_hotspots") or {}
    burn = context.get("burn") or {}
    egms_v = context.get("egms_velocity")
    ground = context.get("ground_motion") if isinstance(context.get("ground_motion"), dict) else {}
    coast = context.get("coast") if isinstance(context.get("coast"), dict) else {}
    if not coast:
        coast = (
            context.get("coastal_erosion")
            if isinstance(context.get("coastal_erosion"), dict)
            else {}
        )
    coast_corr = (
        coast.get("correlation") if isinstance(coast.get("correlation"), dict) else {}
    )
    runoff = context.get("runoff") if isinstance(context.get("runoff"), dict) else {}
    if not runoff:
        runoff = (
            context.get("water_runoff")
            if isinstance(context.get("water_runoff"), dict)
            else {}
        )
    runoff_corr = (
        runoff.get("correlation") if isinstance(runoff.get("correlation"), dict) else {}
    )
    wave = (context.get("marine") or {}).get("wave_height_m")
    if wave is None and isinstance(coast.get("predictive"), dict):
        wave = coast["predictive"].get("wave_height_m")
    hist = context.get("meteo_history") or {}
    burn_count = int(burn.get("count") or 0)
    burn_ha = float(burn.get("area_ha_sum") or 0)
    burn_official = str(burn.get("source") or "") in {"effis-cems", "effis-cems-offline"}
    cdi_class = cdi.get("cdi_class")
    cdi_active = bool(cdi.get("cdi_drought_active"))
    cdi_sev = int(cdi.get("cdi_severity") or 0)
    cdi_official = str(cdi.get("source") or "") in {"edo-cems", "edo-cems-offline"}

    def add(
        module: str,
        level: Level,
        summary: str,
        *,
        elon: float | None = None,
        elat: float | None = None,
    ) -> None:
        if module not in enabled:
            return
        x = lon if elon is None else elon
        y = lat if elat is None else elat
        eid = stable_evidence_id(module, x, y, summary)
        points.append(
            EvidencePoint(
                id=eid,
                lon=x,
                lat=y,
                level=level,
                module=module,
                summary=summary,
                active=True,
            )
        )

    # Predittivo vegetazione/siccità: CDI EDO ufficiale x meteo locale
    dry_meteo = rain < th.rain_dry_mm and tmax >= th.tmax_fire_c
    if cdi_official and cdi_active:
        if cdi_sev >= 4 or (cdi_sev >= 3 and dry_meteo):
            cdi_level: Level = "ALTA"
        elif cdi_sev >= 3 or (cdi_sev >= 2 and dry_meteo):
            cdi_level = "MEDIA"
        else:
            cdi_level = "BASSA"
        add(
            "cdi",
            cdi_level,
            (
                f"CDI EDO {cdi.get('cdi_code') or cdi_class}: {cdi.get('cdi_label') or ''}"
                + ("; meteo secco/caldo → attenzione stress vegetazione" if dry_meteo else "")
            ).strip(),
        )

    # Incendi in corso: FIRMS (monitoraggio) + KBDI/Fosberg (predittivo) × meteo/CDI/NDVI
    fire_wx = context.get("fire_weather") if isinstance(context.get("fire_weather"), dict) else {}
    firms_official = str(fire.get("source") or "").startswith("nasa-firms")
    hotspot = bool(fire.get("hotspot_signal"))
    frp_sum = float(fire.get("frp_sum_mw") or 0)
    kbdi = fire_wx.get("kbdi")
    mffwi = fire_wx.get("mffwi")
    ffwi = fire_wx.get("ffwi")
    wx_peak = mffwi if mffwi is not None else ffwi
    wx_high = (kbdi is not None and float(kbdi) >= th.kbdi_high) or (
        wx_peak is not None and float(wx_peak) >= th.fosberg_high
    )
    wx_very = (kbdi is not None and float(kbdi) >= th.kbdi_very_high) or (
        wx_peak is not None and float(wx_peak) >= th.fosberg_very_high
    )
    veg_stress = (cdi_official and cdi_sev >= 3) or (
        ndvi is not None and float(ndvi) < th.ndvi_low
    )
    dry_wind = (
        tmax >= th.tmax_fire_c and wind >= th.wind_fire_kmh and rain < th.rain_dry_mm
    )
    # Predittivo: KBDI/Fosberg alti × meteo/veg, oppure (compat) NDVI/CDI × meteo secco
    predictive_fire = (wx_high and (dry_wind or veg_stress)) or (dry_wind and veg_stress)
    if hotspot or predictive_fire:
        if hotspot and (frp_sum >= th.firms_frp_high or wx_very or dry_wind):
            level = "ALTA"
        elif hotspot or wx_very or (predictive_fire and veg_stress):
            level = "MEDIA"
        else:
            level = "BASSA"
        bits = []
        if hotspot:
            bits.append(
                f"FIRMS {fire.get('count') or 0} hotspot"
                + (f", FRP {frp_sum:.0f} MW" if frp_sum else "")
            )
        if kbdi is not None:
            bits.append(f"KBDI {float(kbdi):.0f}")
        if wx_peak is not None:
            bits.append(f"Fosberg/mFFWI {float(wx_peak):.0f}")
        if dry_wind:
            bits.append("meteo secco/caldo/ventoso")
        src = "FIRMS+KBDI/Fosberg" if firms_official or fire_wx else "incendio"
        summary = f"Incendi in corso ({src}: " + "; ".join(bits) + "; non FWI EFFIS)"
        events = [e for e in (fire.get("events") or []) if isinstance(e, dict)]
        if events:
            for ev in events[:20]:
                add(
                    "fire",
                    level,
                    summary
                    + (
                        f" · FRP {float(ev['frp']):.0f} MW"
                        if ev.get("frp") is not None
                        else ""
                    ),
                    elon=ev.get("lon"),
                    elat=ev.get("lat"),
                )
        else:
            add("fire", level, summary)

    # Storico aree incendiate EFFIS x meteo attuale (README: NBR/storico + condizioni secche)
    if burn_count > 0 and burn_official:
        dry_now = rain < th.rain_dry_mm and tmax >= th.tmax_fire_c
        windy = wind >= th.wind_fire_kmh
        level = "ALTA" if dry_now and windy else ("MEDIA" if dry_now or burn_ha >= 50 else "BASSA")
        # Prefer event centroid when available
        ev0 = (burn.get("events") or [None])[0] or {}
        add(
            "nbr",
            level,
            (
                f"EFFIS BA storico: {burn_count} perimetri, {burn_ha:.0f} ha"
                + ("; meteo secco/ventoso → attenzione riaccensione/stress" if dry_now else "")
            ),
            elon=ev0.get("lon"),
            elat=ev0.get("lat"),
        )
    elif nbr is not None and float(nbr) < th.nbr_burn:
        add("nbr", "MEDIA", f"NBR basso ({float(nbr):.2f}) — stress/bruciato proxy S2")

    has_fire = any(p.module == "fire" for p in points)
    # Monitoraggio vegetazione: NDVI / dNDVI / z-score / VCI (proxy S2) x contesto
    if ndvi is not None and float(ndvi) < th.ndvi_stress and not has_fire:
        add("ndvi", "BASSA", f"NDVI monitoraggio basso ({float(ndvi):.2f}, proxy S2)")

    if ndvi_delta is not None and float(ndvi_delta) <= th.ndvi_delta_drop:
        add(
            "ndvi_delta",
            "MEDIA",
            f"dNDVI calo storico (delta {float(ndvi_delta):.2f}, proxy S2)",
        )

    vci_hit = vci is not None and float(vci) <= th.vci_low
    z_hit = ndvi_z is not None and float(ndvi_z) <= th.ndvi_zscore_low
    if vci_hit or z_hit:
        bits = []
        if vci_hit:
            bits.append(f"VCI {float(vci):.1f}")
        if z_hit:
            bits.append(f"z-score {float(ndvi_z):.2f}")
        add(
            "vci",
            "MEDIA" if (vci_hit and z_hit) or dry_meteo else "BASSA",
            "Anomalia vegetazione monitoraggio (" + ", ".join(bits) + "; proxy S2)",
        )

    if ndwi is not None and float(ndwi) > th.ndwi_wet and rain >= th.rain_flood_mm:
        level = "ALTA" if rain >= th.rain_flood_high_mm else "MEDIA"
        add("ndwi", level, f"NDWI {float(ndwi):.2f} x pioggia {rain:.0f} mm")

    # Clorofilla acque: CMEMS Chl-a monitoraggio + Med BGC forecast x meteo/onde
    if chl_a is not None or chl_fc is not None:
        obs = float(chl_a) if chl_a is not None else None
        fc = float(chl_fc) if chl_fc is not None else None
        peak = max(v for v in (obs, fc) if v is not None)
        calm_sea = wave is None or float(wave) <= th.wave_chl_calm_m
        warm = tmax >= th.tmax_chl_c
        bloomish = peak >= th.chl_bloom_mg_m3
        elevated = peak >= th.chl_high_mg_m3
        fc_up = (
            obs is not None
            and fc is not None
            and (fc - obs) >= th.chl_forecast_rise_mg_m3
            and fc >= th.chl_high_mg_m3
        )
        if bloomish or elevated or fc_up:
            if bloomish and (calm_sea or warm):
                chl_level: Level = "ALTA"
            elif bloomish or (elevated and fc_up):
                chl_level = "MEDIA"
            else:
                chl_level = "BASSA"
            bits = []
            if obs is not None:
                bits.append(f"obs {obs:.2f} mg/m³")
            if fc is not None:
                bits.append(f"fc {fc:.2f} mg/m³")
            if warm:
                bits.append(f"T≥{th.tmax_chl_c:.0f}°C")
            if calm_sea and wave is not None:
                bits.append(f"onde {float(wave):.1f}m")
            src = "CMEMS" if chl_official or chl else "Chl"
            add(
                "chl",
                chl_level,
                f"{src} clorofilla acque (" + ", ".join(bits) + ")",
                elon=(chl.get("monitoring") or {}).get("lon") if isinstance(chl.get("monitoring"), dict) else None,
                elat=(chl.get("monitoring") or {}).get("lat") if isinstance(chl.get("monitoring"), dict) else None,
            )

    # Spostamento terreno: EGMS (monitoraggio) × pioggia ERA5/forecast (predittivo)
    if ground:
        sev = int(ground.get("severity") or 0)
        mon = ground.get("monitoring") if isinstance(ground.get("monitoring"), dict) else {}
        pred = ground.get("predictive") if isinstance(ground.get("predictive"), dict) else {}
        if sev > 0 or mon.get("active"):
            if sev >= 4:
                g_level: Level = "ALTA"
            elif sev >= 2 or pred.get("active"):
                g_level = "MEDIA"
            else:
                g_level = "BASSA"
            bits = []
            if mon.get("egms_mean_mm_y") is not None:
                bits.append(f"EGMS {float(mon['egms_mean_mm_y']):.2f} mm/anno")
            if pred.get("active"):
                drivers = pred.get("drivers") or []
                bits.append("× " + ",".join(str(d) for d in drivers[:4]))
            hs = (ground.get("hotspots") or [None])[0] or {}
            add(
                "egms",
                g_level,
                "Spostamento terreno (" + "; ".join(bits) + ")",
                elon=hs.get("lon"),
                elat=hs.get("lat"),
            )
    elif egms_v is not None and float(egms_v) <= th.egms_media_mm_y:
        level = "ALTA" if float(egms_v) <= th.egms_alta_mm_y else "MEDIA"
        add("egms", level, f"Velocità media EGMS {float(egms_v):.2f} mm/anno")

    # Deflusso e accumuli: TWI/HAND/flow/depressioni × SCS-CN (ERA5/OM)
    if runoff_corr and (
        runoff_corr.get("monitoring_active")
        or runoff_corr.get("predictive_active")
        or int(runoff_corr.get("severity") or 0) > 0
    ):
        sev = int(runoff_corr.get("severity") or 0)
        if sev >= 4 or (sev >= 3 and runoff_corr.get("combined")):
            r_level: Level = "ALTA"
        elif sev >= 2 or runoff_corr.get("combined"):
            r_level = "MEDIA"
        else:
            r_level = "BASSA"
        mon = runoff.get("monitoring") if isinstance(runoff.get("monitoring"), dict) else {}
        pred = runoff.get("predictive") if isinstance(runoff.get("predictive"), dict) else {}
        r_bits = []
        twi = mon.get("twi") if isinstance(mon.get("twi"), dict) else {}
        hand = mon.get("hand") if isinstance(mon.get("hand"), dict) else {}
        pits = (
            mon.get("closed_depressions")
            if isinstance(mon.get("closed_depressions"), dict)
            else {}
        )
        if twi.get("max") is not None:
            r_bits.append(f"TWI {float(twi['max']):.1f}")
        if hand.get("min_m") is not None:
            r_bits.append(f"HAND {float(hand['min_m']):.1f}m")
        if pits.get("max_depth_m") is not None:
            r_bits.append(f"dep {float(pits['max_depth_m']):.1f}m")
        if pred.get("runoff_mm") is not None:
            r_bits.append(f"SCS-CN Q {float(pred['runoff_mm']):.1f}mm")
        drivers = runoff_corr.get("drivers") or []
        if drivers:
            r_bits.append("× " + ",".join(str(d) for d in drivers[:4]))
        focus = mon.get("focus") if isinstance(mon.get("focus"), dict) else {}
        summary = "Deflusso/accumuli (" + "; ".join(r_bits) + ")"
        pit_list = pits.get("pits") if isinstance(pits.get("pits"), list) else []
        hotspots = mon.get("hotspots") if isinstance(mon.get("hotspots"), list) else []
        placed = False
        for pit in pit_list[:12]:
            if not isinstance(pit, dict):
                continue
            depth = float(pit.get("depth") or 0)
            add(
                "runoff",
                r_level,
                summary + f" · depressione {depth:.1f} m",
                elon=pit.get("lon"),
                elat=pit.get("lat"),
            )
            placed = True
        for hs in hotspots[:8]:
            if not isinstance(hs, dict):
                continue
            add(
                "runoff",
                r_level,
                summary
                + (
                    f" · TWI {float(hs['twi']):.1f}"
                    if hs.get("twi") is not None
                    else " · hotspot TWI"
                ),
                elon=hs.get("lon"),
                elat=hs.get("lat"),
            )
            placed = True
        if not placed:
            add(
                "runoff",
                r_level,
                summary,
                elon=focus.get("lon"),
                elat=focus.get("lat"),
            )
    else:
        # Legacy: sole depressioni DEM se manca il pacchetto runoff
        for pit in context.get("dem_pits") or []:
            depth = float(pit.get("depth", 0))
            if depth >= th.pit_alta_m:
                level = "ALTA"
            elif depth >= th.pit_media_m:
                level = "MEDIA"
            else:
                level = "BASSA"
            add(
                "runoff",
                level,
                f"Depressione DEM ~{depth:.1f} m",
                elon=float(pit["lon"]),
                elat=float(pit["lat"]),
            )

    if wind >= th.wind_strong_kmh:
        add("meteo", "MEDIA", f"Vento intenso previsto (~{wind:.0f} km/h)")

    # Erosione costiera: MNDWI/dMNDWI (monitoraggio CoastSat-like) × mare mosso (predittivo)
    if coast_corr and (
        coast_corr.get("monitoring_active")
        or coast_corr.get("predictive_active")
        or int(coast_corr.get("severity") or 0) > 0
    ):
        sev = int(coast_corr.get("severity") or 0)
        if sev >= 4 or (sev >= 3 and coast_corr.get("combined")):
            c_level: Level = "ALTA"
        elif sev >= 2 or coast_corr.get("combined"):
            c_level = "MEDIA"
        else:
            c_level = "BASSA"
        mon = coast.get("monitoring") if isinstance(coast.get("monitoring"), dict) else {}
        pred = coast.get("predictive") if isinstance(coast.get("predictive"), dict) else {}
        bits: list[str] = []
        if mon.get("dmndwi") is not None:
            bits.append(f"dMNDWI {float(mon['dmndwi']):+.2f}")
        elif mon.get("mndwi") is not None:
            bits.append(f"MNDWI {float(mon['mndwi']):.2f}")
        if pred.get("wave_height_max_7d_m") is not None:
            bits.append(f"Hs max {float(pred['wave_height_max_7d_m']):.1f}m")
        elif pred.get("wave_height_m") is not None:
            bits.append(f"Hs {float(pred['wave_height_m']):.1f}m")
        drivers = coast_corr.get("drivers") or []
        if drivers:
            bits.append("× " + ",".join(str(d) for d in drivers[:4]))
        sp = coast.get("sample_point") if isinstance(coast.get("sample_point"), dict) else {}
        add(
            "coast",
            c_level,
            "Erosione costiera (" + "; ".join(bits) + ")",
            elon=sp.get("lon"),
            elat=sp.get("lat"),
        )
    elif wave is not None and float(wave) >= th.wave_high_m:
        # Legacy: solo onda senza pacchetto costa
        add("coast", "MEDIA", f"Moto ondoso elevato (~{float(wave):.1f} m)")

    hist_max = hist.get("rain_mm_max_day")
    if hist_max is not None and rain >= float(hist_max) * 0.9 and rain >= th.rain_flood_mm:
        add(
            "meteo_history",
            "MEDIA",
            "Pioggia vicina/oltre massimo giornaliero dello storico recente",
        )

    # Attach threshold meta on context for callers that persist result
    context.setdefault("_thresholds_used", thresholds_public_dict(th))
    context.setdefault("_modules_enabled", sorted(enabled))
    return points


def stable_evidence_id(module: str, lon: float, lat: float, summary: str) -> str:
    # Hash full summary: multi-point runoff/fire can share lon/lat with distinct tips.
    raw = f"{module}:{lon:.5f}:{lat:.5f}:{summary}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
