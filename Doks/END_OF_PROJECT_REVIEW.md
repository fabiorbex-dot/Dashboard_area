# Limiti restanti (onesti) — report di chiusura

> **Reminder assolto:** report schematico da condividere con stakeholder prima del go-live.  
> Lessico: *screening*, *hypothesis*, *approx*, *preview ≠ COG full*, *partial_errors*, *proxy*.  
> Il sistema **non** sostituisce piani di protezione civile né perizie certificate.

Caso studio: **Nardò (LE)** — SAAS predittivo EO×DEM×meteo×storico → evidenze + PDF.

---

## 1. Dati (connettori)

### Implementato
- ISTAT packagato + GeoJSON di riferimento; Open-Meteo forecast/archive/marine
- Planetary Computer preview: Sentinel-2 indici, Sentinel-1 VV approx, COP DEM GLO-30; **EFFIS Burnt Areas** ufficiale (WFS); **EDO CDI** ufficiale (WCS); **CMEMS Chl-a** ufficiale; **NASA FIRMS** hotspot ufficiale + KBDI/Fosberg proxy
- EGMS via CSV upload (ufficiale CLMS) × ERA5/ERA5-Land via Open-Meteo + forecast; Tinitaly via file upload; OSM basemap config
- SSRF allowlist; limiti px/bytes; `partial_errors` senza abort job; fallback offline se `USE_LIVE_CONNECTORS=false`

### Parziale / proxy
- EO **preview ≤256px** (default 128) → screening, **non** pipeline COG full-res
- Hotspot = **NASA FIRMS ufficiale**; KBDI/Fosberg = screening da ERA5/OM (regola: non chiamare FWI se non EFFIS/CEMS)
- Provenienza layer + badge UI/PDF + gate `is_analysis_ready` (rasterio) introdotti
- Monitoraggio NDVI/dNDVI/z-score/VCI e NDWI/NBR/DEM etichettati **proxy/preview** (CLMS NDVI ufficiale richiede CDSE auth); clorofilla acque = **CMEMS ufficiale** (non più NDCI S2)
- CDI EDO = **ufficiale** predittivo (SPI×SMA×FAPAR); GeoTIFF WCS uint8 categorico
- Tinitaly **solo file** (analitico solo se GeoTIFF analysis-ready)
- EGMS = **ufficiale CLMS** via CSV upload (Archive API live richiede auth); × pioggia **ERA5** + suolo **ERA5-Land** via Open-Meteo (canale proxy) + forecast
- SAR: VV dB approx; burn storico = EFFIS ufficiale (BA osservato; predittività in fusion con meteo)

### Fuori scope / da validare
- Download/processamento COG full; mosaici multi-data operativi; CLMS NDVI / EGMS Archive con credential
- FWI/FRP certificati; Tinitaly come servizio live autenticato
- Validazione radiometrica/atmosferica scene per decisioni vincolanti

### Rischio se usato senza perizie
Trattare indici preview o hotspot come misura certificata di vegetazione, incendio o deformazione → falsi positivi/negativi e responsabilità tecnica.

Dettaglio fonti: `Doks/CONNECTORS.md`.

---

## 2. Motore analitico

### Implementato
- Catalogo moduli allineato alla bozza; fusion contesto → `EvidencePoints` con id stabili
- Persistenza evidenze; PATCH active on/off (**mai** DELETE)
- Idrologia screening (priority-flood / D8 / pits) su griglia DEM
- Soglie esposte con forma API e disclaimer; PDF di screening con tabelle contesto

### Parziale / proxy
- Idrologia su DEM **preview** (non Tinitaly full / DEM nativo ad alta densità)
- Soglie con `status=hypothesis` (allineate bozza HTML, non normativa)
- Griglia piccola può **sottostimare pits** / percorsi di deflusso
- Layer evidenza in mappa UI = marker, non raster analitici

### Fuori scope / da validare
- Calibrazione idrologica/meteo-climatica sito-specifica
- Accettazione soglie da esperti dominio / protezione civile
- Ensemble, incertezza quantitativa, backtesting storico sistematico

### Rischio se usato senza perizie
Interpretare soglie `hypothesis` o pit screening come soglie operative di allerta → decisioni errate su rischio idraulico/incendio.

Dettaglio: `Doks/ENGINE.md`, `Doks/REPORT_PDF.md`.

---

## 3. Prodotto / UX

### Implementato
- Frontend React: login JWT, AOI ISTAT (es. Nardò/Lecce/Gallipoli), selezione moduli
- Job create/poll, mappa OSM + marker evidenze, toggle active, download PDF firmato
- API completa auth/job/evidence/report/upload

### Parziale / proxy
- Disegno **poligono libero** non in UI (API lo supporta; c’era in bozza HTML)
- Layer **raster satellitari** della bozza non migrati
- Grafici meteo storici avanzati non in UI (solo KPI/context)
- Dipendenza operativa da API + worker locali/staging

### Fuori scope / da validare
- Parità feature col monolite HTML prototipo
- UX accessibilità WCAG formale, i18n, design system ente
- Viewer multi-tenant white-label

### Rischio se usato senza perizie
Operatori che si fidano di KPI/PDF senza layer EO spaziali né validazione in campo → overconfidence sullo screening.

Dettaglio: `Doks/FRONTEND.md`.

---

## 4. Piattaforma

### Implementato
- Docker Compose: db PostGIS, Redis, migrate, api, worker; bind localhost
- Rate limit IP in-process; quota job/tenant 24h; `/health`, `/ready`, `/metrics`
- Retention FS (`STORAGE_RETENTION_DAYS`); script `pg_dump`; runbook rotazione segreti
- Produzione fail-closed: no debug, secret/DB forti, **no seed bootstrap**, **coda redis**, CORS non-localhost
- Docs OpenAPI disabilitati in production; header sicurezza + HSTS in prod

### Parziale / proxy
- Rate limit **per processo** (non cluster-wide)
- Metriche contatori processo, non Prometheus multi-label
- Storage filesystem montato (non S3/MinIO)
- Backup logico manuale/cron (non PITR/WAL)

### Fuori scope / da validare
- Autoscaling/HPA, multi-region, WAF dedicato
- Rate-limit/gateway condiviso multi-replica
- Observability full (tracing, SLO formali)

### Rischio se usato senza perizie
Deploy multi-replica senza rate-limit condiviso → costi/DoS; backup non provati → perdita dati; bootstrap lasciato attivo → account di default.

Dettaglio: `Doks/PLATFORM.md`, `Doks/GO_LIVE.md`.

---

## 5. Qualità / go-live

### Implementato
- Pytest unit + integration + security; CI SAST (Ruff, Bandit, pip-audit, Semgrep) + build Frontend + npm audit
- Script SAST locale e **smoke API** (`Scripts/smoke_api.py`)
- Checklist go-live e hardening settings produzione
- Threat model e policy segreti/log (`THREAT_MODEL`, `SECURITY`, `SECRETS`, `LOGGING`)

### Parziale / proxy
- CI offline (`USE_LIVE_CONNECTORS=false`): non prova rete PC/Open-Meteo
- Smoke = happy path, non load/chaos/E2E browser
- Nessun Playwright/Cypress; lint frontend minimo (solo `tsc` in build)
- Owner sicurezza ancora da nominare operativamente

### Fuori scope / da validare
- Pen-test esterno, audit accessibilità, certificazioni ISO/SOC
- Validazione scientifica continua post-rilascio
- Contract test con fornitori dati terzi

### Rischio se usato senza perizie
“CI verde” scambiato per idoneità decisional-grade; go-live senza smoke/staging o senza accettazione limiti → uso improprio in contesti vincolanti.

Dettaglio: `Doks/QUALITY.md`, `Doks/GO_LIVE.md`.

---

## Sintesi executive

| Area | Maturità onesta | Blocco tipico al go-live |
|------|-----------------|---------------------------|
| Dati | Screening con proxy EO/meteo | Confondere preview con COG/FWI ufficiale |
| Motore | Fusion + hypothesis thresholds | Usare soglie come normativa PC |
| UX | Operativo base | Mancanza layer raster / disegno AOI |
| Piattaforma | Staging-ready | Multi-replica / backup / secret ops |
| Qualità | SAST+pytest+smoke | Nessuna garanzia scientifica |

**Raccomandazione:** go-live **pilota / screening** su staging o produzione ristretta solo dopo checklist `GO_LIVE.md` e firma di accettazione di questo report da parte dell’ente utilizzatore.
