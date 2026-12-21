# Architettura SAAS — Dashboard Area Comunale

Caso studio: **Nardò (LE)**. Prodotto modulare e predittivo che incrocia indici EO, DEM, meteo e storico per evidenze territoriali e report PDF decisionali.

## Principi

1. **Trust boundary chiaro**: il browser non chiama mai fonti esterne sensibili in modo diretto per logica di business; tutto passa da Backend/Workers con allowlist SSRF.
2. **Least privilege**: ruoli applicativi e DB separati (API read/write limitato, worker batch, migrator).
3. **Fail closed**: AOI, upload e job di analisi rifiutati se validazione o firma falliscono.
4. **Niente segreti in codice**: solo variabili d’ambiente / secret store.
5. **SAST obbligatoria** in CI e pre-commit (Bandit, Ruff, Semgrep, pip-audit).

## Contesto a componenti

```
┌─────────────┐     HTTPS/JWT      ┌──────────────────┐
│  Frontend   │ ─────────────────► │     Backend      │
│  (Vite/TS)  │ ◄───────────────── │   FastAPI API    │
└─────────────┘   JSON / signed    └────────┬─────────┘
                                            │
                    ┌───────────────────────┼───────────────────────┐
                    ▼                       ▼                       ▼
             ┌────────────┐          ┌────────────┐          ┌────────────┐
             │  Database  │          │   Cache    │          │  Storage   │
             │ PG+PostGIS │          │   Redis    │          │ S3/MinIO   │
             └────────────┘          └─────┬──────┘          └─────▲──────┘
                                           │ enqueue               │
                                           ▼                       │
                                    ┌────────────┐          ┌──────┴─────┐
                                    │  Workers   │ ───────► │   Engine   │
                                    │  (async)   │          │ fusion EO  │
                                    └─────┬──────┘          └────────────┘
                                          │
                                          ▼
                               Fonti allowlistate
                               (PC, Open-Meteo, ISTAT, …)
```

## Cartelle e responsabilità

| Cartella | Ruolo |
|----------|--------|
| `Frontend/` | UI viewer, layer on/off, selezione AOI, download PDF firmato |
| `Backend/` | AuthN/Z, validazione input, proxy fonti, orchestrazione job, API report |
| `Engine/` | Incrocio indici × meteo × DEM × storico; regole di evidenza (non alert certificati) |
| `Workers/` | Fetch scene, cache storico, generazione PDF, job lunghi |
| `Database/` | Schema, migrazioni Alembic, ruoli SQL least-privilege |
| `Cache/` | Client Redis tipizzato; chiavi namespaced; TTL; **niente pickle** |
| `Storage/` | Path sanitizzati, upload con magic-byte check, URL firmati |
| `Infrastructure/` | Docker Compose, reverse proxy, CI SAST |
| `Scripts/` | Utility operative (migrate, backup, retention) |
| `Tests/` | Unit/integration/security regression |
| `Doks/` | Architettura, threat model, runbook sicurezza |

## Flusso funzionale (alto livello)

1. Utente autentica → JWT short-lived + refresh ruotato.
2. Seleziona AOI (comune ISTAT / poligono) → validazione geometria (max vertici, area, CRS WGS84).
3. Backend persiste **AnalysisJob** (Postgres/SQLite) e lo mette in coda (`memory` o Redis).
4. Worker consuma la coda, chiama connettori (`meteo` / `eo` / `dem` via SSRF allowlist), esegue Engine fusion, aggiorna `result`.
5. Engine produce **EvidencePoints** (accendibili/spegnibili, non eliminabili) + `context_summary`.
6. Worker genera PDF di screening in Storage; API espone `…/report` + download con token firmato a TTL breve (`Doks/REPORT_PDF.md`).

Dettaglio connettori: `Doks/CONNECTORS.md`.

Migrazioni: `Scripts/migrate.ps1` (Alembic). Worker: `Scripts/run_worker.ps1`.
Piattaforma (compose, quota, readiness, backup/retention): `Doks/PLATFORM.md`.  
Qualità / go-live: `Doks/QUALITY.md`, `Doks/GO_LIVE.md`.  
Limiti onesti di chiusura: `Doks/END_OF_PROJECT_REVIEW.md`.

## Moduli analitici (allineati alla bozza HTML)

- Vegetazione: NDVI (+ delta storico)
- Acqua/allagamenti: NDWI/MNDWI × DEM/isoipse × pioggia
- Incendi: FRP/FWI, NBR, correlazione NDVI basso × vento × T × assenza pioggia
- Movimento suolo: EGMS / SAR (+ delta)
- Costa: erosione / NDCI acque
- Overlay: meteo Open-Meteo, DEM/isoipse, OSM base, limiti ISTAT

## Sicurezza by design (sintesi)

Vedi `THREAT_MODEL.md`, `SECURITY.md`, `LOGGING.md`, `SECRETS.md`. Controlli chiave:

- Allowlist host outbound (anti-SSRF)
- Validazione Pydantic su ogni input API
- Upload: size limit, content-type + magic bytes, scan path traversal
- Header di sicurezza HTTP, CORS esplicito, rate limit
- Secrets solo da env/secret manager (`SecretStr`); mai in log
- Logging strutturato JSON con redaction automatica + `X-Request-ID`
- PDF: solo rendering da template trusted + dati sanitizzati
- SAST/SCA in CI; fail on high/critical
