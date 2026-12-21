# Piattaforma — deploy, limiti, operatività

## Stack runtime

| Componente | Ruolo | Compose service |
|------------|--------|-----------------|
| FastAPI API | Auth, job, report, health | `api` |
| Worker | Coda analisi + PDF | `worker` |
| Postgres+PostGIS | Persistenza | `db` |
| Redis | Coda job (`QUEUE_BACKEND=redis`) | `redis` |
| Alembic one-shot | Migrazioni all’avvio stack | `migrate` |

Avvio tipico (da root repo, con `.env` valorizzato):

```bash
docker compose -f Infrastructure/docker-compose.yml up --build -d
```

Bind solo su `127.0.0.1` per DB/Redis/API: mettere un reverse proxy TLS davanti in produzione.

## Controlli piattaforma

| Controllo | Dove | Note |
|-----------|------|------|
| Rate limit IP | `RATE_LIMIT_PER_MINUTE` (default 120/min) | Sliding window in-process; non condiviso tra repliche |
| Quota job/tenant | `MAX_JOBS_PER_TENANT_DAY` (default 50 / 24h) | Conta `analysis_jobs.created_at` |
| Liveness | `GET /api/v1/health` | Sempre 200 se processo vivo |
| Readiness | `GET /api/v1/ready` | DB obbligatorio; Redis se `queue_backend=redis` |
| Metriche base | `GET /api/v1/metrics` | Contatori processo (`jobs_queued_total`, `rate_limited_total`) |
| Retention storage | `STORAGE_RETENTION_DAYS` + `Scripts/retention_storage.py` | Upload/report su FS locale |
| Backup DB | `Scripts/backup_postgres.ps1` / `.sh` | `pg_dump` via compose `exec` |

## Variabili rilevanti

Vedi `.env.example`. In produzione:

- `ENVIRONMENT=production`, `DEBUG=false`, `SECRET_KEY` forte
- `DATABASE_URL` / `POSTGRES_PASSWORD` non deboli (validati a boot)
- `QUEUE_BACKEND=redis`
- CORS ristretto al frontend reale
- `USE_LIVE_CONNECTORS` solo se rete outbound allowlistata

## Rotazione segreti (runbook sintetico)

1. Generare nuovo `SECRET_KEY` (≥32 char) nello secret store.
2. Deploy API+worker con chiave nuova → JWT esistenti invalidati (re-login).
3. Ruotare `POSTGRES_PASSWORD` aggiornando secret + `DATABASE_URL` + recreate `db` credentials / user password.
4. Se Redis ha AUTH, aggiornare `REDIS_URL` e recreate `redis`/`api`/`worker`.
5. Non loggare valori; verificare `safe_public_dict` / SAST.

## Limiti onesti (piattaforma)

- Rate limit **per processo**, non cluster-wide (serve Redis/gateway condiviso in multi-replica).
- Metriche **non** Prometheus-native (niente histogram/labels multi-dim).
- Storage = filesystem montato, non S3/MinIO ancora.
- Backup = dump logico manuale/cron; niente PITR/WAL shipping configurato.
- Nessun autoscaling, HPA, o multi-region.
- Health API container usa HTTP locale; readiness Redis saltata se coda `memory`.
