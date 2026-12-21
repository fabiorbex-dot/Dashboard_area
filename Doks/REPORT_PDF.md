# Report PDF

## Flusso

1. Worker completa analisi (connettori live/offline → fusion).
2. Genera PDF trusted-template (`reportlab`) da `result` + `context_summary`.
3. Salva in `Storage/data/tenants/<tenant>/reports/` (path sanitizzati, magic `%PDF`).
4. API espone download con **token firmato a TTL breve** (`STORAGE_SIGNED_URL_TTL_SECONDS`).

## Endpoint

| Metodo | Path | Auth |
|--------|------|------|
| `POST` | `/api/v1/analysis/jobs/{id}/report` | sì (rigenera) |
| `GET` | `/api/v1/analysis/jobs/{id}/report` | sì (link firmato) |
| `GET` | `/api/v1/reports/download?token=…` | token firmato |

## Contenuto attuale

- Meta job / live flag
- Tabella contesto (meteo, NDVI/NDWI approx, DEM approx, fonti)
- Tabella evidenze
- Errori parziali connettori
- Disclaimer + elenco fonti non ancora integrate

## Sicurezza

- Nessun HTML utente: escape XML per Paragraph ReportLab
- Nessun secret nel PDF
- Token download: JWT `type=report_download` + check prefisso tenant
