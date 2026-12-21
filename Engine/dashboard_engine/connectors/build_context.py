"""Assemble analysis context from AOI + full connector suite."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

from app.core.config import get_settings
from app.core.logging_utils import get_logger
from dashboard_engine.aoi_geom import approx_area_km2, bbox, centroid, ring_from_aoi
from dashboard_engine.connectors import cmems_chl as chl_conn
from dashboard_engine.connectors import coastal_erosion as coast_conn
from dashboard_engine.connectors import dem as dem_conn
from dashboard_engine.connectors import edo_drought as edo_conn
from dashboard_engine.connectors import effis_burnt as effis_ba
from dashboard_engine.connectors import egms as egms_conn
from dashboard_engine.connectors import eo_indices as eo_conn
from dashboard_engine.connectors import era5_hydro as era5_conn
from dashboard_engine.connectors import fire_weather as fw_conn
from dashboard_engine.connectors import firms_hotspots as firms_conn
from dashboard_engine.connectors import istat as istat_conn
from dashboard_engine.connectors import meteo as meteo_conn
from dashboard_engine.connectors import osm as osm_conn
from dashboard_engine.connectors import water_runoff as runoff_conn
from dashboard_engine.connectors.stac import register_s2_mosaic
from dashboard_engine.modules import resolve_enabled_modules
from dashboard_engine.provenance.meta import catalog_context_layers, maturity_badge, meta_to_dict
from dashboard_engine.thresholds import get_thresholds, thresholds_public_dict

log = get_logger("dac.connectors.context")


async def build_analysis_context(aoi: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    ring, rings, istat_meta = await _resolve_ring(aoi)
    lon, lat = centroid(ring)
    # BBox over all exterior rings (isole / MultiPolygon ufficiale ISTAT)
    if rings and len(rings) > 1:
        all_pts = [p for r in rings for p in r]
        bb = bbox(all_pts if len(all_pts) >= 2 else ring)
        area = sum(approx_area_km2(r) for r in rings)
    else:
        bb = bbox(ring)
        area = approx_area_km2(ring)

    enabled = sorted(resolve_enabled_modules(aoi))
    base: dict[str, Any] = {
        "lon": lon,
        "lat": lat,
        "bbox": bb,
        "aoi_ring": [[float(p[0]), float(p[1])] for p in ring],
        "aoi_rings": [
            [[float(p[0]), float(p[1])] for p in r] for r in (rings or [ring])
        ],
        "area_km2": round(area, 3),
        "aoi_kind": aoi.get("kind"),
        "istat": istat_meta,
        "osm": osm_conn.basemap_config(bb),
        "enabled_modules": enabled,
        "modules": enabled,
        "thresholds": thresholds_public_dict(),
        "sources": {},
        "partial_errors": [],
        "map_layers": {},
    }

    if not settings.use_live_connectors:
        log.info("connectors_offline_fallback")
        offline = {**base, **_offline_fallback(lon, lat, bbox=bb, ring=ring), "live": False}
        _attach_ground_motion(offline)
        if isinstance(offline.get("coast"), dict):
            _apply_coast_payload(offline, offline["coast"])
        _attach_water_runoff(offline)
        offline["map_layers"] = _build_map_layers(
            bbox=bb,
            stac={"latest_id": None},
            coast=offline.get("coast") if isinstance(offline.get("coast"), dict) else None,
            ring=ring,
        )
        return _attach_provenance(offline)

    egms_key = aoi.get("egms_object_key")
    tinitaly_key = aoi.get("tinitaly_object_key")
    cache_key = (
        str(aoi.get("istat_code")).strip()
        if aoi.get("kind") == "istat" and aoi.get("istat_code")
        else None
    )

    tasks = [
        _guard("meteo", meteo_conn.fetch_meteo(lon, lat)),
        _guard("meteo_history", meteo_conn.fetch_meteo_history(lon, lat)),
        _guard("meteo_panel", meteo_conn.fetch_meteo_panel(lon, lat)),
        _guard("era5_hydro", era5_conn.fetch_era5_hydro_history(lon, lat)),
        _guard(
            "coast",
            coast_conn.fetch_coastal_erosion(bb, lon=lon, lat=lat, cache_key=cache_key),
        ),
        _guard(
            "dem",
            dem_conn.fetch_dem_summary(
                bb,
                tinitaly_object_key=tinitaly_key,
                ring=ring,
                rings=rings or [ring],
                cache_key=cache_key,
            ),
        ),
        _guard("eo", eo_conn.fetch_eo_indices(bb, cache_key=cache_key)),
    ]
    if egms_key:
        tasks.append(_guard("egms", egms_conn.fetch_egms_from_storage(str(egms_key), bb)))

    results = await asyncio.gather(*tasks)

    ctx = {**base, "live": True}
    for name, payload, err in results:
        if err:
            ctx["partial_errors"].append({"connector": name, "error": err})
            continue
        if not payload:
            continue
        if name == "meteo":
            ctx.update(
                {
                    "tmax_c": payload.get("tmax_c"),
                    "rain_mm": payload.get("rain_mm"),
                    "wind_kmh": payload.get("wind_kmh"),
                    "meteo": payload,
                }
            )
            ctx["sources"]["meteo"] = payload.get("source")
        elif name == "meteo_history":
            ctx["meteo_history"] = payload
            ctx["sources"]["meteo_history"] = payload.get("source")
        elif name == "meteo_panel":
            ctx["meteo_panel"] = payload
            ctx["sources"]["meteo_panel"] = payload.get("source")
        elif name == "era5_hydro":
            ctx["era5_hydro"] = payload
            ctx["sources"]["era5_hydro"] = payload.get("source")
        elif name == "coast":
            _apply_coast_payload(ctx, payload)
        elif name == "dem":
            ctx["dem_pits"] = payload.get("dem_pits") or []
            ctx["flow_lines"] = payload.get("flow_lines") or []
            ctx["flow_cells"] = payload.get("flow_cells") or 0
            ctx["contours"] = payload.get("contours") or []
            ctx["hydro_overlay_png"] = payload.get("hydro_overlay_png")
            ctx["hydro_overlay_bounds"] = payload.get("hydro_overlay_bounds")
            ctx["hydro_bbox"] = payload.get("hydro_bbox")
            ctx["hydro_grid"] = payload.get("hydro_grid")
            ctx["elevation_mean_m_approx"] = payload.get("elevation_mean_m_approx")
            ctx["isoipse_m_suggested"] = payload.get("isoipse_m_suggested")
            ctx["dem"] = payload
            ctx["sources"]["dem"] = payload.get("source")
            if payload.get("tinitaly"):
                ctx["sources"]["tinitaly"] = "tinitaly-ingv-file"
        elif name == "eo":
            ctx["ndvi"] = payload.get("ndvi")
            ctx["ndvi_delta"] = payload.get("ndvi_delta")
            ctx["dndvi"] = payload.get("dndvi", payload.get("ndvi_delta"))
            ctx["ndvi_zscore"] = payload.get("ndvi_zscore")
            ctx["vci"] = payload.get("vci")
            ctx["ndwi"] = payload.get("ndwi")
            ctx["nbr"] = payload.get("nbr")
            ctx["chl"] = payload.get("chl")
            ctx["chl_a_mg_m3"] = payload.get("chl_a_mg_m3")
            ctx["chl_a_forecast_mg_m3"] = payload.get("chl_a_forecast_mg_m3")
            ctx["ndci"] = payload.get("ndci")  # compat: ora Chl-a mg/m3
            ctx["fire_hotspots"] = payload.get("fire")
            ctx["fire_weather"] = payload.get("fire_weather")
            ctx["burn"] = payload.get("burn")
            ctx["cdi"] = payload.get("cdi")
            if isinstance(payload.get("burn"), dict):
                ctx["sources"]["burn"] = payload["burn"].get("source") or "effis-cems"
            if isinstance(payload.get("cdi"), dict):
                ctx["sources"]["cdi"] = payload["cdi"].get("source") or "edo-cems"
            if isinstance(payload.get("chl"), dict):
                ctx["sources"]["chl"] = payload["chl"].get("source") or "cmems"
            if isinstance(payload.get("fire"), dict):
                ctx["sources"]["fire"] = payload["fire"].get("source") or "nasa-firms"
            if isinstance(payload.get("fire_weather"), dict):
                ctx["sources"]["fire_weather"] = payload["fire_weather"].get("source")
            ctx["sar"] = payload.get("sar")
            ctx["eo"] = payload
            ctx["sources"]["eo"] = payload.get("source")
            # Mosaic id comes from the pinned S2 scene (same scenes until a newer
            # useful one exists). Register only when the pin has no search id.
            stac_block = payload.get("stac") if isinstance(payload.get("stac"), dict) else {}
            mosaic_id = stac_block.get("mosaic_search_id")
            if not mosaic_id:
                mosaic_id = await register_s2_mosaic(bb)
            ctx["map_layers"] = _build_map_layers(
                bbox=bb,
                stac=(payload.get("stac") if isinstance(payload.get("stac"), dict) else {}),
                coast=ctx.get("coast") if isinstance(ctx.get("coast"), dict) else None,
                ring=ring,
                mosaic_search_id=mosaic_id,
            )
        elif name == "egms":
            ctx["egms"] = payload
            ctx["egms_velocity"] = payload.get("mean_velocity_mm_y")
            ctx["sources"]["egms"] = payload.get("source")

    ctx["sources"]["osm"] = "openstreetmap"
    if istat_meta:
        ctx["sources"]["istat"] = istat_meta.get("source")

    ctx.setdefault("tmax_c", 0)
    ctx.setdefault("rain_mm", 0)
    ctx.setdefault("wind_kmh", 0)
    ctx.setdefault("dem_pits", [])
    ctx.setdefault("flow_lines", [])
    ctx.setdefault("flow_cells", 0)
    ctx.setdefault("contours", [])
    ctx.setdefault("hydro_overlay_png", None)
    ctx.setdefault("hydro_overlay_bounds", None)
    ctx.setdefault("map_layers", {})
    _attach_ground_motion(ctx)
    _attach_water_runoff(ctx)
    # Coast may arrive after EO in gather order — refresh MNDWI layer item if present
    if isinstance(ctx.get("coast"), dict) and isinstance(ctx.get("map_layers"), dict):
        mon = ctx["coast"].get("monitoring") if isinstance(ctx["coast"].get("monitoring"), dict) else {}
        if mon.get("current_id") and "mndwi" in ctx["map_layers"]:
            ctx["map_layers"]["mndwi"]["item_id"] = mon.get("current_id")
    return _attach_provenance(ctx)


def _attach_ground_motion(ctx: dict[str, Any]) -> None:
    """Build EGMS × ERA5/forecast correlation package on context."""
    meteo = ctx.get("meteo") if isinstance(ctx.get("meteo"), dict) else {}
    daily = meteo.get("daily") if isinstance(meteo.get("daily"), dict) else {}
    rain_list = daily.get("rain_mm") or []
    fc_7d = None
    try:
        vals = [float(x) for x in rain_list[:7] if x is not None]
        fc_7d = round(sum(vals), 1) if vals else None
    except (TypeError, ValueError):
        fc_7d = None
    gm = egms_conn.correlate_ground_motion(
        ctx.get("egms") if isinstance(ctx.get("egms"), dict) else None,
        ctx.get("era5_hydro") if isinstance(ctx.get("era5_hydro"), dict) else None,
        forecast_rain_mm=float(ctx.get("rain_mm") or 0) if ctx.get("rain_mm") is not None else None,
        forecast_rain_7d_mm=fc_7d,
    )
    ctx["ground_motion"] = gm
    if ctx.get("egms_velocity") is None and isinstance(ctx.get("egms"), dict):
        ctx["egms_velocity"] = ctx["egms"].get("mean_velocity_mm_y")


def _forecast_rain_7d_mm(ctx: dict[str, Any]) -> float | None:
    meteo = ctx.get("meteo") if isinstance(ctx.get("meteo"), dict) else {}
    daily = meteo.get("daily") if isinstance(meteo.get("daily"), dict) else {}
    rain_list = daily.get("rain_mm") or []
    try:
        vals = [float(x) for x in rain_list[:7] if x is not None]
        return round(sum(vals), 1) if vals else None
    except (TypeError, ValueError):
        return None


def _attach_water_runoff(ctx: dict[str, Any]) -> None:
    """Build DEM hydro (TWI/HAND/flow/pits) × SCS-CN predictive pack."""
    th = get_thresholds(
        (ctx.get("threshold_overrides") or None)
        if isinstance(ctx.get("threshold_overrides"), dict)
        else None
    )
    th_dict = {
        "twi_high": th.twi_high,
        "hand_low_m": th.hand_low_m,
        "scs_runoff_media_mm": th.scs_runoff_media_mm,
        "scs_runoff_alta_mm": th.scs_runoff_alta_mm,
        "pit_media_m": th.pit_media_m,
        "ndwi_wet": th.ndwi_wet,
        "rain_flood_mm": th.rain_flood_mm,
        "egms_soil_wet": th.egms_soil_wet,
    }
    rain_mm = ctx.get("rain_mm")
    pack = runoff_conn.build_water_runoff_pack(
        ctx.get("dem") if isinstance(ctx.get("dem"), dict) else None,
        ctx.get("era5_hydro") if isinstance(ctx.get("era5_hydro"), dict) else None,
        forecast_rain_mm=float(rain_mm) if rain_mm is not None else None,
        forecast_rain_7d_mm=_forecast_rain_7d_mm(ctx),
        ndwi=float(ctx["ndwi"]) if ctx.get("ndwi") is not None else None,
        thresholds=th_dict,
    )
    ctx["runoff"] = pack
    ctx["water_runoff"] = pack
    ctx["sources"]["runoff"] = pack.get("source")
    pred = pack.get("predictive") if isinstance(pack.get("predictive"), dict) else {}
    if pred.get("runoff_mm") is not None:
        ctx["scs_runoff_mm"] = pred.get("runoff_mm")
    mon = pack.get("monitoring") if isinstance(pack.get("monitoring"), dict) else {}
    twi = mon.get("twi") if isinstance(mon.get("twi"), dict) else {}
    if twi.get("max") is not None:
        ctx["twi_max"] = twi.get("max")
    hand = mon.get("hand") if isinstance(mon.get("hand"), dict) else {}
    if hand.get("min_m") is not None:
        ctx["hand_min_m"] = hand.get("min_m")


def _build_map_layers(
    *,
    bbox: list[float],
    stac: dict[str, Any],
    coast: dict[str, Any] | None = None,
    ring: list[list[float]] | None = None,
    mosaic_search_id: str | None = None,
) -> dict[str, Any]:
    """Descriptors for AOI-clipped index tiles/previews (PC, tipo preview).

    Prefer ``mosaic_search_id`` for map tiles (full AOI / multi-MGRS). Keep
    ``item_id`` as fallback for single-scene crop (PDF overlay) and offline.
    """
    item_id = stac.get("latest_id")
    # Mosaic: keep full AOI bbox (multi-ring / province). Single-item: tight ring.
    if mosaic_search_id:
        bb = [float(x) for x in bbox[:4]]
    elif ring and len(ring) >= 3:
        lons = [float(p[0]) for p in ring]
        lats = [float(p[1]) for p in ring]
        bb = [min(lons), min(lats), max(lons), max(lats)]
    else:
        bb = [float(x) for x in bbox[:4]]
    fonte = (
        "Planetary Computer Sentinel-2 L2A mosaic tiles"
        if mosaic_search_id
        else "Planetary Computer Sentinel-2 L2A tiles/preview"
    )
    common = {
        "collection": "sentinel-2-l2a",
        "bbox": bb,
        "tipo": "preview",
        "fonte": fonte,
        "mosaic_search_id": mosaic_search_id,
    }
    layers: dict[str, Any] = {
        "ndvi": {
            **common,
            "item_id": item_id,
            "expression": "(B08-B04)/(B08+B04-2000)",
            "rescale": "0,0.9",
            "colormap_name": "rdylgn",
            "label": "NDVI",
        },
        "ndwi": {
            **common,
            "item_id": item_id,
            "expression": "(B03-B08)/(B03+B08-2000)",
            "rescale": "-0.6,0.4",
            "colormap_name": "rdbu",
            "label": "NDWI",
        },
        "nbr": {
            **common,
            "item_id": item_id,
            "expression": "(B8A-B12)/(B8A+B12-2000)",
            "rescale": "-0.3,0.8",
            "colormap_name": "rdylgn",
            "label": "NBR",
        },
        "mndwi": {
            **common,
            "item_id": (
                ((coast or {}).get("monitoring") or {}).get("current_id")
                if isinstance((coast or {}).get("monitoring"), dict)
                else item_id
            ),
            "expression": "(B03-B11)/(B03+B11-2000)",
            "rescale": "-0.6,0.6",
            "colormap_name": "rdbu",
            "label": "MNDWI costa",
        },
    }
    return layers


def _apply_coast_payload(ctx: dict[str, Any], payload: dict[str, Any]) -> None:
    """Attach coastal erosion package and derive marine fields for Chl fusion."""
    ctx["coast"] = payload
    ctx["coastal_erosion"] = payload
    ctx["sources"]["coast"] = payload.get("source")
    mon = payload.get("monitoring") if isinstance(payload.get("monitoring"), dict) else {}
    pred = payload.get("predictive") if isinstance(payload.get("predictive"), dict) else {}
    if mon.get("mndwi") is not None:
        ctx["mndwi"] = mon.get("mndwi")
    if mon.get("dmndwi") is not None:
        ctx["dmndwi"] = mon.get("dmndwi")
    # Compat: wave height still used by Chl calm-sea rule
    ctx["marine"] = {
        "source": "open-meteo/marine",
        "wave_height_m": pred.get("wave_height_m"),
        "wave_direction_deg": pred.get("wave_direction_deg"),
        "wave_period_s": pred.get("wave_period_s"),
        "wave_height_max_m": pred.get("wave_height_max_7d_m"),
        "swell_wave_height_max_7d_m": pred.get("swell_wave_height_max_7d_m"),
        "rough_sea_hours_hs_ge_1_5": pred.get("rough_sea_hours_hs_ge_1_5"),
        "from_coast": True,
    }
    ctx["sources"]["marine"] = "open-meteo/marine"


def _attach_provenance(ctx: dict[str, Any]) -> dict[str, Any]:
    """Mandatory layer provenance + maturity badge for UI/PDF."""
    from dashboard_engine.provenance.meta import LayerMeta

    ref = date.today()
    layers = catalog_context_layers(ref_date=ref, live=bool(ctx.get("live")))
    istat = ctx.get("istat") if isinstance(ctx.get("istat"), dict) else {}
    if istat and istat.get("tipo") == "ufficiale" and not istat.get("error"):
        level = str(istat.get("level") or "comune")
        layers.append(
            LayerMeta(
                layer=(
                    "confine_provincia_ufficiale_istat"
                    if level == "provincia"
                    else "confine_comune_ufficiale_istat"
                ),
                tipo="ufficiale",
                fonte=str(istat.get("fonte") or "ISTAT confini amministrativi"),
                data_riferimento=ref,
                crs=str(istat.get("crs") or "EPSG:4326"),
                unita="geometria",
                note=(
                    f"{istat.get('name') or ''} · codice {istat.get('istat_code')} · "
                    f"release {istat.get('release') or 'n/d'} · {istat.get('source')}"
                ).strip(" ·"),
            )
        )
    burn = ctx.get("burn") if isinstance(ctx.get("burn"), dict) else {}
    if burn and str(burn.get("product") or "").startswith("burnt_area_ufficiale_effis"):
        layers.append(
            LayerMeta(
                layer="burnt_area_ufficiale_effis",
                tipo="ufficiale" if burn.get("source") == "effis-cems" else "proxy",
                fonte=str(
                    burn.get("source")
                    or "EFFIS/CEMS Burnt Areas WFS"
                ),
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="ha",
                note=str(
                    burn.get("note")
                    or "Storico/NRT ufficiale; predittività via fusion con meteo/NDVI"
                ),
            )
        )

    cdi = ctx.get("cdi") if isinstance(ctx.get("cdi"), dict) else {}
    if cdi and str(cdi.get("product") or "").startswith("cdi_ufficiale_edo"):
        layers.append(
            LayerMeta(
                layer="cdi_ufficiale_edo",
                tipo="ufficiale" if cdi.get("source") == "edo-cems" else "proxy",
                fonte="EDO/CEMS Combined Drought Indicator WCS (cdiad)",
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="classe_cdi",
                note=str(
                    cdi.get("note")
                    or "SPI×SMA×FAPAR ufficiale; predittività locale × meteo in fusion"
                ),
            )
        )
        fapar = cdi.get("fapar_anomaly") if isinstance(cdi.get("fapar_anomaly"), dict) else {}
        if fapar:
            layers.append(
                LayerMeta(
                    layer="fapar_anomaly_ufficiale_edo",
                    tipo="ufficiale" if cdi.get("source") == "edo-cems" else "proxy",
                    fonte="EDO/CEMS FAPAR anomaly WCS (fpanv)",
                    data_riferimento=ref,
                    crs="EPSG:4326",
                    unita="classe_anomalia",
                    note=str(fapar.get("note") or "Input vegetazione del CDI"),
                )
            )

    chl = ctx.get("chl") if isinstance(ctx.get("chl"), dict) else {}
    if chl and str(chl.get("product") or "").startswith("chl_a_ufficiale_cmems"):
        mon = chl.get("monitoring") if isinstance(chl.get("monitoring"), dict) else {}
        fc = chl.get("forecast") if isinstance(chl.get("forecast"), dict) else {}
        layers.append(
            LayerMeta(
                layer=str(mon.get("product") or "chl_a_ufficiale_cmems_oc_l4"),
                tipo="ufficiale" if chl.get("source") == "cmems" else "proxy",
                fonte="CMEMS Ocean Colour MED Chl-a (WMTS GetFeatureInfo)",
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="mg_m-3",
                note="Monitoraggio L4 gap-free (fallback L3); non NDCI S2 proxy",
            )
        )
        layers.append(
            LayerMeta(
                layer=str(fc.get("product") or "chl_a_ufficiale_cmems_med_bgc_forecast"),
                tipo="ufficiale" if chl.get("source") == "cmems" else "proxy",
                fonte="CMEMS Med MFC BGC Analysis/Forecast (chl)",
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="mg_m-3",
                note="Predittivo ~10 giorni; fusion × meteo/onde",
            )
        )

    egms = ctx.get("egms") if isinstance(ctx.get("egms"), dict) else {}
    if egms and str(egms.get("product") or "").startswith("egms_ufficiale"):
        layers.append(
            LayerMeta(
                layer="egms_ufficiale_clms_upload",
                tipo="ufficiale" if str(egms.get("source") or "").startswith("egms") else "proxy",
                fonte="EGMS CLMS (CSV upload prodotto ufficiale)",
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="mm_anno",
                note=str(
                    egms.get("note")
                    or "Monitoraggio InSAR; Archive API live richiede auth CLMS"
                ),
            )
        )

    hydro = ctx.get("era5_hydro") if isinstance(ctx.get("era5_hydro"), dict) else {}
    if hydro and str(hydro.get("product") or "").startswith("rain_era5"):
        layers.append(
            LayerMeta(
                layer="rain_era5_proxy_open_meteo",
                tipo="proxy",
                fonte="ERA5 precip + ERA5-Land soil moisture via Open-Meteo",
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="mm",
                note=str(
                    hydro.get("note")
                    or "Precip ERA5 (OM); suolo ERA5-Land; predittivo × EGMS in fusion"
                ),
            )
        )

    fire = ctx.get("fire_hotspots") if isinstance(ctx.get("fire_hotspots"), dict) else {}
    if fire and str(fire.get("product") or "").startswith("fire_hotspot_ufficiale_firms"):
        layers.append(
            LayerMeta(
                layer="fire_hotspot_ufficiale_firms",
                tipo="ufficiale" if str(fire.get("source") or "").startswith("nasa-firms") else "proxy",
                fonte="NASA FIRMS VIIRS/MODIS Active Fire (Europe NRT CSV)",
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="hotspot_frp_mw",
                note=str(
                    fire.get("note")
                    or "Monitoraggio incendi in corso; NON FWI EFFIS/CEMS"
                ),
            )
        )

    fire_wx = ctx.get("fire_weather") if isinstance(ctx.get("fire_weather"), dict) else {}
    if fire_wx and str(fire_wx.get("product") or "").startswith("fire_weather_proxy"):
        layers.append(
            LayerMeta(
                layer="fire_weather_proxy_kbdi_fosberg",
                tipo="proxy",
                fonte="KBDI (ERA5) + Fosberg/mFFWI (Open-Meteo forecast)",
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="indice",
                note=str(
                    fire_wx.get("note")
                    or "Predittivo screening; non FWI EFFIS/CEMS"
                ),
            )
        )

    coast = ctx.get("coast") if isinstance(ctx.get("coast"), dict) else {}
    if coast and str(coast.get("product") or "").startswith("coastal_erosion_proxy"):
        mon = coast.get("monitoring") if isinstance(coast.get("monitoring"), dict) else {}
        pred = coast.get("predictive") if isinstance(coast.get("predictive"), dict) else {}
        layers.append(
            LayerMeta(
                layer=str(mon.get("product") or "shoreline_proxy_mndwi_s2"),
                tipo="preview",
                fonte=str(mon.get("fonte") or "Planetary Computer Sentinel-2 L2A preview PNG"),
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="mndwi_adimensionale",
                note=str(
                    mon.get("note")
                    or "CoastSat-like MNDWI; non prodotto CoastSat ufficiale IT"
                ),
            )
        )
        layers.append(
            LayerMeta(
                layer=str(pred.get("product") or "marine_rough_sea_proxy_open_meteo"),
                tipo="proxy",
                fonte=str(pred.get("fonte") or "Open-Meteo Marine forecast"),
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="m",
                note=str(
                    pred.get("note")
                    or "Predittivo mare mosso × delta linea costa in fusion"
                ),
            )
        )

    runoff = ctx.get("runoff") if isinstance(ctx.get("runoff"), dict) else {}
    if runoff and str(runoff.get("product") or "").startswith("water_runoff_proxy"):
        mon = runoff.get("monitoring") if isinstance(runoff.get("monitoring"), dict) else {}
        pred = runoff.get("predictive") if isinstance(runoff.get("predictive"), dict) else {}
        layers.append(
            LayerMeta(
                layer=str(mon.get("product") or "terrain_hydro_proxy_dem"),
                tipo="preview",
                fonte=str(mon.get("fonte") or "COP DEM GLO-30 / Tinitaly hydrology"),
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="twi_hand_m_flow",
                note=str(
                    mon.get("note")
                    or "TWI/HAND/flow/depressioni screening su griglia DEM"
                ),
            )
        )
        layers.append(
            LayerMeta(
                layer=str(pred.get("product") or "runoff_proxy_scs_cn_era5_open_meteo"),
                tipo="proxy",
                fonte=str(
                    pred.get("fonte")
                    or "SCS-CN × ERA5/ERA5-Land + Open-Meteo forecast rain"
                ),
                data_riferimento=ref,
                crs="EPSG:4326",
                unita="mm",
                note=str(
                    pred.get("note")
                    or "Predittivo deflusso SCS-CN; CN proxy senza carta uso suolo"
                ),
            )
        )

    dem_payload = ctx.get("dem") if isinstance(ctx.get("dem"), dict) else {}
    tinitaly = dem_payload.get("tinitaly") if dem_payload else None
    if tinitaly and tinitaly.get("analysis_ready"):
        layers.append(
            LayerMeta(
                layer="dem_ufficiale_tinitaly_file",
                tipo="ufficiale",
                fonte="Tinitaly INGV (file upload analysis-ready)",
                data_riferimento=ref,
                crs=str(tinitaly.get("crs") or "EPSG:32633"),
                unita="m",
                note="GeoTIFF georiferito con nodata; non preview PNG",
            )
        )
    elif tinitaly:
        layers.append(
            LayerMeta(
                layer="dem_proxy_tinitaly_file",
                tipo="proxy",
                fonte="Tinitaly INGV file (non analysis-ready)",
                data_riferimento=ref,
                crs=str(tinitaly.get("crs") or "N/A"),
                unita="m",
                note=str(
                    tinitaly.get("analysis_gate")
                    or "registrato ma non usato in calcoli ufficiali"
                ),
            )
        )

    ctx["layers_provenance"] = [meta_to_dict(m) for m in layers]
    tipos = {m.tipo for m in layers}
    if "ufficiale" in tipos and tipos <= {"ufficiale"}:
        ctx["data_maturity"] = "ufficiale"
        ctx["data_maturity_badge"] = maturity_badge("ufficiale")
    elif "ufficiale" in tipos:
        ctx["data_maturity"] = "misto"
        ctx["data_maturity_badge"] = "Misto (ufficiale + screening)"
    else:
        ctx["data_maturity"] = "screening"
        ctx["data_maturity_badge"] = maturity_badge("proxy")
    return ctx


async def _resolve_ring(
    aoi: dict[str, Any],
) -> tuple[list[list[float]], list[list[list[float]]], dict[str, Any] | None]:
    if aoi.get("kind") == "istat" and aoi.get("istat_code"):
        try:
            resolved = await istat_conn.resolve_istat_aoi(str(aoi["istat_code"]))
            ring = resolved["ring"]
            rings = resolved.get("rings") or [ring]
            return ring, rings, {
                "istat_code": resolved.get("istat_code"),
                "name": resolved.get("name"),
                "province": resolved.get("province"),
                "region": resolved.get("region"),
                "level": resolved.get("level"),
                "source": resolved.get("source"),
                "tipo": resolved.get("tipo") or "ufficiale",
                "fonte": resolved.get("fonte"),
                "release": resolved.get("release"),
                "crs": resolved.get("crs") or "EPSG:4326",
            }
        except Exception as exc:
            log.warning("istat_resolve_failed err=%s", type(exc).__name__)
            ring = ring_from_aoi({"kind": "polygon"})
            return (
                ring,
                [ring],
                {"error": type(exc).__name__, "istat_code": aoi.get("istat_code")},
            )
    ring = ring_from_aoi(aoi)
    return ring, [ring], None


async def _guard(
    name: str, coro
) -> tuple[str, dict[str, Any] | None, str | None]:
    try:
        return name, await coro, None
    except Exception as exc:
        log.warning("connector_failed name=%s err=%s", name, type(exc).__name__)
        return name, None, type(exc).__name__


def _offline_fallback(
    lon: float,
    lat: float,
    *,
    bbox: list[float] | None = None,
    ring: list[list[float]] | None = None,
) -> dict[str, Any]:
    return {
        "tmax_c": 28.0,
        "rain_mm": 22.0,
        "wind_kmh": 18.0,
        "aoi_ring": ring,
        "bbox": bbox,
        "ndvi": 0.45,
        "ndvi_delta": -0.02,
        "dndvi": -0.02,
        "ndvi_zscore": -0.4,
        "vci": 55.0,
        "ndwi": -0.1,
        "nbr": 0.3,
        "chl": chl_conn.offline_cmems_chl_stub(lon=lon, lat=lat),
        "chl_a_mg_m3": 0.35,
        "chl_a_forecast_mg_m3": 0.28,
        "ndci": 0.35,  # compat: Chl-a mg/m3
        "meteo": {
            "source": "offline",
            "rain_mm": 22.0,
            "daily": {"rain_mm": [22.0, 8.0, 5.0, 0.0, 0.0, 12.0, 3.0]},
        },
        "dem_pits": [
            {"lon": lon, "lat": lat, "depth": 2.5, "ha": 0.4, "catchHa": 12.0, "z": 40.0}
        ],
        "flow_lines": [
            [
                [lon - 0.01, lat + 0.008],
                [lon - 0.004, lat + 0.003],
                [lon, lat],
            ],
            [
                [lon + 0.008, lat + 0.006],
                [lon + 0.003, lat + 0.002],
                [lon, lat],
            ],
        ],
        "dem": {
            "source": "offline",
            "dem_pits": [
                {"lon": lon, "lat": lat, "depth": 2.5, "ha": 0.4, "catchHa": 12.0, "z": 40.0}
            ],
            "flow_cells": 14,
            "flow_lines": [
                [
                    [lon - 0.01, lat + 0.008],
                    [lon - 0.004, lat + 0.003],
                    [lon, lat],
                ],
                [
                    [lon + 0.008, lat + 0.006],
                    [lon + 0.003, lat + 0.002],
                    [lon, lat],
                ],
            ],
            "hydro": {
                "dem_pits": [
                    {
                        "lon": lon,
                        "lat": lat,
                        "depth": 2.5,
                        "ha": 0.4,
                        "catchHa": 12.0,
                        "z": 40.0,
                    }
                ],
                "flow_cells": 14,
                "flow_lines": [
                    [
                        [lon - 0.01, lat + 0.008],
                        [lon - 0.004, lat + 0.003],
                        [lon, lat],
                    ],
                    [
                        [lon + 0.008, lat + 0.006],
                        [lon + 0.003, lat + 0.002],
                        [lon, lat],
                    ],
                ],
                "twi": {"max": 9.5, "p90": 8.2, "mean": 5.1},
                "hand": {"min_m": 0.8, "p10_m": 1.2, "mean_m": 4.5},
                "flow_accumulation": {
                    "max_cells": 420.0,
                    "p90_cells": 180.0,
                    "stream_cells": 14,
                    "threshold_cells": 200.0,
                },
                "hotspots": [
                    {
                        "lon": lon,
                        "lat": lat,
                        "twi": 9.5,
                        "hand_m": 0.8,
                        "flow_acc": 220.0,
                        "z": 40.0,
                    }
                ],
            },
        },
        "elevation_mean_m_approx": 45.0,
        "isoipse_m_suggested": [25, 50, 75],
        "flow_cells": 14,
        "meteo_history": {
            "source": "offline",
            "days": 30,
            "tmax_c_mean": 27.0,
            "rain_mm_sum": 40.0,
            "wind_kmh_mean": 16.0,
        },
        "era5_hydro": era5_conn.offline_era5_hydro_stub(lon=lon, lat=lat),
        "coast": coast_conn.offline_coastal_erosion_stub(lon=lon, lat=lat),
        "fire_hotspots": firms_conn.offline_firms_stub(lon=lon, lat=lat),
        "fire_weather": fw_conn.offline_fire_weather_stub(lon=lon, lat=lat),
        "burn": effis_ba.offline_effis_burnt_stub(lon=lon, lat=lat),
        "cdi": edo_conn.offline_edo_drought_stub(lon=lon, lat=lat),
        "sar": {"vv_db_approx": -12.0},
        "egms": egms_conn.offline_egms_stub(lon=lon, lat=lat),
        "egms_velocity": -3.5,
        "sources": {
            "meteo": "offline",
            "meteo_history": "offline",
            "era5_hydro": "open-meteo/era5-offline",
            "coast": "coast-offline",
            "marine": "open-meteo/marine",
            "dem": "offline",
            "runoff": "dem+era5+open-meteo",
            "eo": "offline",
            "burn": "effis-cems-offline",
            "cdi": "edo-cems-offline",
            "chl": "cmems-offline",
            "fire": "nasa-firms-offline",
            "fire_weather": "open-meteo/era5-offline",
            "egms": "egms-offline",
            "osm": "openstreetmap",
            "istat": "istat-catalog-ufficiale",
        },
    }
