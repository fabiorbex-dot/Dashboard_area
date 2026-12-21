# Connettori dati (fase completa)

## Principi

- Outbound solo via `safe_*` + **allowlist SSRF**
- Download raster limitati (`CONNECTOR_RASTER_MAX_PX`, max bytes)
- Errore connettore → `partial_errors`, job continua
- `USE_LIVE_CONNECTORS=false` → fallback offline deterministico

## Matrice fonti

| Step | Modulo | Fonte | Output chiave |
|------|--------|-------|----------------|
| ISTAT | `istat.py` | confini ufficiali statici: prima hit → `Storage/.../reference/istat/{code}.geojson` (local forever); seed da packagato / API `confini-amministrativi.it` solo al miss | ring/rings AOI (`tipo: ufficiale`) |
| Meteo | `meteo.py` | Open-Meteo forecast | T, pioggia, vento |
| Storico | `meteo.py` | Open-Meteo archive | medie / max storico |
| Marine | `meteo.py` | Open-Meteo marine | moto ondoso |
| CDI (predittivo) | `edo_drought.py` | **EDO/CEMS** WCS `cdiad` | Combined Drought Indicator **ufficiale** (SPI×SMA×FAPAR) |
| FAPAR/SMA anomalia | `edo_drought.py` | EDO WCS `fpanv`/`smian` | companion **ufficiali** del CDI |
| NDVI monitoraggio | `eo_indices.py` | PC Sentinel-2 preview | NDVI, dNDVI, z-score, VCI (**proxy**; CLMS richiede CDSE auth) |
| NDWI | `eo_indices.py` | PC Sentinel-2 preview | acqua proxy |
| NBR | `eo_indices.py` | PC Sentinel-2 | stress/bruciato proxy (residuo) |
| Chl-a monitoraggio | `cmems_chl.py` | **CMEMS** Ocean Colour MED L4/L3 | Chl-a **ufficiale** (mg/m³) |
| Chl-a predittivo | `cmems_chl.py` | **CMEMS** Med MFC BGC `006_014` | forecast Chl-a **ufficiale** |
| Incendi in corso | `firms_hotspots.py` + `fire_weather.py` | **NASA FIRMS** VIIRS/MODIS + **KBDI/Fosberg** (ERA5/OM) | monitoraggio ufficiale + predittivo (≠ FWI EFFIS) |
| Burnt Areas | `effis_burnt.py` | **EFFIS/CEMS** WFS | storico/NRT **ufficiale** (sostituisce MODIS 64A1) |
| SAR | `eo_indices.py` | PC Sentinel-1 RTC | VV dB approx |
| Spostamento terreno | `egms.py` + `era5_hydro.py` | **EGMS** CSV upload (CLMS ufficiale) × **ERA5** precip / **ERA5-Land** soil (Open-Meteo) + forecast | monitoraggio InSAR + predittivo carico idrico |
| DEM | `dem.py` | PC COP DEM GLO-30 | quota + isoipse suggerite |
| Tinitaly | `dem.py` | file upload (registrazione) | meta file INGV |
| OSM | `osm.py` | tile.openstreetmap.org | basemap config |
| EO full-res | config | preview fino a **256px** | screening (COG full = futuro) |

## Allowlist host

`planetarycomputer.microsoft.com`, `api.open-meteo.com`, `archive-api.open-meteo.com`, `marine-api.open-meteo.com`, `tile.openstreetmap.org`, `raw.githubusercontent.com`, `maps.effis.emergency.copernicus.eu`, `forest-fire.emergency.copernicus.eu`, `drought.emergency.copernicus.eu`, `wmts.marine.copernicus.eu`, `firms.modaps.eosdis.nasa.gov`

## AOI opzionali

- `egms_object_key`: `tenants/<id>/uploads/<file>.csv`
- `tinitaly_object_key`: `tenants/<id>/uploads/<file>.tif|asc|…`

## Provenienza layer (obbligatoria)

- Schema: `layer`, `tipo` (`proxy`|`ufficiale`|`preview`), `fonte`, `data_riferimento`, `crs`, `unita`
- Sidecar YAML/JSON accanto ai file; in job → `context_summary.layers_provenance`
- Naming: `*_proxy_*` / `*_ufficiale_*` / `preview_*` — mai `fwi.tif` nudo
- Gate analitico: `dashboard_engine.provenance.is_analysis_ready` (rasterio)
- Badge UI/PDF: **Screening (proxy)** vs **Dato ufficiale**
- Regola agente: `.cursor/rules/dati.mdc`

## Limiti restanti (onesti)

- **Tinitaly** solo file upload (niente stream nativo INGV); analitico solo se analysis-ready
- **Burnt Areas** = EFFIS/CEMS ufficiale (`burnt_area_ufficiale_effis`); BA è osservato, la predittività è BA×meteo×NDVI in fusion
- **CDI** = EDO/CEMS ufficiale (`cdi_ufficiale_edo`); predittivo vegetazione/siccità (già SPI×SMA×FAPAR); fusion locale × meteo Open-Meteo
- **NDVI continuo ufficiale CLMS** non scaricabile senza auth CDSE → monitoraggio NDVI/dNDVI/z-score/VCI resta **proxy/preview S2**
- **Chl-a** = CMEMS ufficiale via WMTS GetFeatureInfo (Ocean Colour + Med BGC forecast); sostituisce NDCI S2 proxy
- **Spostamento terreno** = EGMS CLMS ufficiale (CSV upload; Archive API live richiede auth) × pioggia **ERA5** + suolo **ERA5-Land** via Open-Meteo + forecast
- **Incendi in corso** = NASA FIRMS ufficiale (VIIRS/MODIS) + KBDI/Fosberg screening da ERA5/Open-Meteo; **mai** etichettare come FWI (solo EFFIS/CEMS)
- **EO preview ≠ COG full**: raster fino a 256px; PNG non in calcoli ufficiali; CDI WCS è uint8 categorico
- Indici S2 e DEM in contesto/PDF restano **proxy/preview**; CDI/EFFIS BA/CMEMS Chl/EGMS/FIRMS = ufficiali; ERA5/KBDI via OM = proxy; errori → `partial_errors`
- Report complessivo: `Doks/END_OF_PROJECT_REVIEW.md`
