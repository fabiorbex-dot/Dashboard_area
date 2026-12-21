# Sicurezza operativa e SAST

## Controlli statici (obbligatori)

| Tool | Cosa rileva | Quando |
|------|-------------|--------|
| **Ruff** | Bug pattern, import rischiosi, stile | pre-commit + CI |
| **Bandit** | Insecure calls (`eval`, `pickle`, `assert` security, shell) | pre-commit + CI |
| **Semgrep** | OWASP/SSRF/path traversal regole custom | CI |
| **pip-audit** | CVE dipendenze Python | CI |
| **npm audit** (Frontend) | CVE JS | CI |

Policy CI: **fail** su severity Bandit HIGH/CRITICAL e su finding Semgrep `ERROR`.

## Checklist pre-merge (sicurezza)

- [ ] Nessun segreto/hardcoded credential
- [ ] Nuovi host outbound aggiunti solo in allowlist (`Backend/app/core/ssrf.py`)
- [ ] Nuovi endpoint con auth + validazione schema
- [ ] Upload: limiti e magic-byte check aggiornati
- [ ] Query DB parametrizzate
- [ ] Test di regressione sicurezza dove applicabile (`Tests/security/`)

## Header HTTP attesi (Backend)

- `Content-Security-Policy` (API: default-src 'none' + frame-ancestors 'none')
- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: no-referrer`
- `Permissions-Policy` restrittiva
- `Strict-Transport-Security` (in produzione dietro HTTPS)

## Gestione segreti e log

Policy complete:

- `Doks/SECRETS.md` — source of truth, `SecretStr`, rotazione, checklist
- `Doks/LOGGING.md` — campi ammessi, redaction, divieti body auth

In codice:

- Secrets tipizzati in `Settings` (`SecretStr`) + `safe_public_dict()`
- Redaction automatica: `app.core.logging_utils.RedactingFilter`
- Access log senza `Authorization` / body login: `RequestLoggingMiddleware`

## Contatti incidente

- Owner sicurezza: _(nominare prima del go-live — vedi `Doks/GO_LIVE.md` §0)_
- Owner operativo: _(nominare prima del go-live)_
- Escalation: seguire rotazione segreti in `Doks/PLATFORM.md` e checklist `GO_LIVE.md`
