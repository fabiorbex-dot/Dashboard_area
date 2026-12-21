# Go-live checklist — Dashboard Area Comunale

Uso: staging → produzione. Barrare solo dopo verifica. Il prodotto resta **screening predittivo**, non certificazione né strumento di protezione civile.

## 0. Prerequisiti

- [ ] Owner sicurezza e owner operativo nominati
- [ ] Dominio / TLS reverse proxy davanti a `127.0.0.1:8000`
- [ ] DB e Redis **non** esposti pubblicamente
- [ ] Secret store (o vault) per `SECRET_KEY`, `POSTGRES_PASSWORD`, eventuali credenziali Redis
- [ ] Lettura `Doks/END_OF_PROJECT_REVIEW.md` (limiti onesti) condivisa con stakeholder

## 1. Config produzione (fail-closed)

| Variabile | Valore atteso |
|-----------|----------------|
| `ENVIRONMENT` | `production` |
| `DEBUG` | `false` |
| `SECRET_KEY` | ≥32 char, non `replace-` / `local-dev-` |
| `SEED_BOOTSTRAP_ADMIN` | `false` |
| `QUEUE_BACKEND` | `redis` |
| `DATABASE_URL` | host non loopback/deboli |
| `CORS_ORIGINS` | solo origin HTTPS reali (no localhost, no `*`) |
| `USE_LIVE_CONNECTORS` | `true` solo se outbound allowlistato; altrimenti `false` |
| `LOG_LEVEL` | `INFO` o superiore (mai `DEBUG`) |
| `LOG_JSON` | `true` |

Boot API deve **fallire** se queste regole non sono rispettate (`Settings.harden_production`).

## 2. Deploy stack

```bash
# .env produzione valorizzato; poi:
docker compose -f Infrastructure/docker-compose.yml up --build -d
```

- [ ] Servizio `migrate` completed successfully
- [ ] `GET /api/v1/health` → ok
- [ ] `GET /api/v1/ready` → ready (database + redis)
- [ ] Worker in esecuzione e consuma coda
- [ ] OpenAPI `/docs` **non** raggiungibile in production

## 3. Identità e accesso

- [ ] Admin creato fuori band bootstrap (provisioning controllato)
- [ ] Ruoli `ente` / `privato` / `viewer` verificati su tenant di prova
- [ ] JWT short-lived + refresh; nessun secret in UI oltre token sessionStorage
- [ ] CORS frontend punta solo al dominio ufficiale

## 4. Qualità pre-cutover

- [ ] CI `sast` verde sull’ultimo commit
- [ ] `Scripts/run_sast_local.ps1` verde su macchina release
- [ ] Smoke staging: `Scripts/smoke_api.ps1` → `SMOKE OK`
- [ ] Un job con `USE_LIVE_CONNECTORS=true` (se abilitato) mostra disclaimer / `partial_errors` gestiti
- [ ] PDF scaricabile via URL firmato a TTL breve

## 5. Operatività giorno-0

- [ ] Cron/retention: `python Scripts/retention_storage.py` (o dry-run periodico)
- [ ] Backup: `Scripts/backup_postgres.ps1` / `.sh` + test restore su ambiente clone
- [ ] Alerting minimo su `/ready` 503 e restart container
- [ ] Runbook rotazione segreti (`Doks/PLATFORM.md`) a portata di mano

## 6. Criterio “go / no-go”

**GO** solo se checklist 1–5 ok **e** gli stakeholder accettano esplicitamente i limiti in `END_OF_PROJECT_REVIEW.md` (preview EO, soglie `hypothesis`, non uso decisional-only senza perizie).

**NO-GO** se: seed bootstrap ancora on, coda memory in prod, CORS aperto, ready fail, smoke fail, o pressione a usare output come certificazione ufficiale.
