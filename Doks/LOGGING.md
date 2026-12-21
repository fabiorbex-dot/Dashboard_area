# Policy di logging

## Obiettivi

- Tracciabilità operativa (request_id, job_id, tenant_id, latenza, status)
- **Zero leakage** di secrets, token, password, connection string complete
- Formato strutturato (JSON) adatto a SIEM / log aggregation

## Cosa si può loggare

| Campo | OK | Note |
|-------|----|------|
| `request_id` | sì | UUID per correlazione |
| `method`, `path`, `status`, `duration_ms` | sì | path senza query sensibili |
| `tenant_id`, `user_id` | sì | identificativi, non PII estese |
| `job_id`, moduli analitici | sì | |
| body login/password | **no** | mai |
| header `Authorization` | **no** | solo `[REDACTED]` |
| `SECRET_KEY`, DB URL con password | **no** | |
| stacktrace | sì (non-prod) | in prod: messaggio + codice errore, dettaglio internamente sanitizzato |

## Livelli

- `DEBUG`: solo `development` / `staging` se esplicitamente abilitato
- `INFO`: access log, job lifecycle
- `WARNING`: validazione fallita, rate limit, host outbound rifiutato
- `ERROR`: eccezioni gestite senza payload sensibili
- `CRITICAL`: fallimenti secrets/config all’avvio

## Implementazione

- Filter di redaction: `Backend/app/core/logging_utils.py`
- Middleware access log: `RequestLoggingMiddleware`
- Config livello via `LOG_LEVEL` / `LOG_JSON`

## Divieti di codice

- Niente `print()` di configurazione o token
- Niente `logger.info(settings)` / dump di `os.environ`
- Niente log del body su `/auth/login` e `/auth/refresh`
