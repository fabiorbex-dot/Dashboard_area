# Qualità — test, SAST, smoke

## Cosa copre la qualità oggi

| Layer | Dove | Cosa prova |
|-------|------|------------|
| Unit | `Tests/unit/` | Motore (fusion/hydrology/modules), PDF, AOI, retention, rate limit |
| Integration | `Tests/integration/` | Auth → job → worker memory → evidence/PDF; quota piattaforma |
| Security | `Tests/security/` | SSRF, upload FS, secret redaction, AOI bounds, report storage |
| SAST CI | `.github/workflows/sast.yml` | Ruff, Bandit, pip-audit, Semgrep, pytest, frontend build, npm audit |
| SAST locale | `Scripts/run_sast_local.ps1` | Ruff, Bandit, pip-audit, pytest (+ npm audit Frontend) |
| Smoke go-live | `Scripts/smoke_api.py` | health/ready/login/job/report su istanza reale |

## Come eseguire

```powershell
# SAST + unit/integration (offline connectors in CI)
.\Scripts\run_sast_local.ps1

# Smoke su stack già su (API + worker; preferire USE_LIVE_CONNECTORS=false la prima volta)
$env:SMOKE_PASSWORD = "<bootstrap-or-admin-password>"
.\Scripts\smoke_api.ps1
```

## Criteri di accettazione (qualità)

1. `pytest` verde in CI con `USE_LIVE_CONNECTORS=false` e `QUEUE_BACKEND=memory`
2. Frontend `npm run build` + `npm audit` senza vulnerabilità high+
3. Smoke OK su staging prima del go-live
4. Nessun segreto in log (`Tests/security/test_secrets_and_logs.py`)
5. In `ENVIRONMENT=production`: seed bootstrap off, coda Redis, CORS non-localhost (fail-closed a boot)

## Limiti qualità (onesti)

- CI **non** esegue compose end-to-end né chiamate live a Planetary Computer / Open-Meteo
- Smoke è happy-path operativo, non load test né chaos
- Nessuna suite E2E browser (Playwright/Cypress) né lint frontend dedicato
- Semgrep in CI; locale dipende dalla tool install (script SAST locale non obbliga Semgrep CLI)
- Copertura scientifica delle soglie = fuori scope QA software (serve validazione dominio)
