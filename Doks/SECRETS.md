# Gestione dei secrets

## Principi

1. **Source of truth**: variabili d’ambiente o secret manager (mai codice, mai git).
2. **In memoria tipizzati**: `pydantic.SecretStr` — `__repr__` / `__str__` non espongono il valore.
3. **Minima superficie**: solo i processi che ne hanno bisogno ricevono quel secret.
4. **Rotazione**: JWT signing key e password DB devono poter ruotare senza redeploy del codice.
5. **Fail closed**: avvio bloccato se secret mancanti o deboli in `production`.

## Secrets applicativi

| Secret | Uso | Rotazione |
|--------|-----|-----------|
| `SECRET_KEY` | firma JWT HS256 | periodica; invalida access token in corso |
| `BOOTSTRAP_ADMIN_PASSWORD` | solo bootstrap locale / primo seed | rimuovere dopo utenti DB |
| `DATABASE_URL` | credenziali Postgres | con rotazione role DB |
| `REDIS_URL` | se con AUTH | come sopra |
| (futuro) token Planetary Computer / API keys | outbound EO | per provider |

## Local vs produzione

| Ambiente | Come |
|----------|------|
| Local | `.env` (gitignore) da `.env.example` |
| CI | GitHub Actions secrets / env job |
| Produzione | Secret manager (Azure Key Vault / AWS Secrets Manager / Doppler / ecc.) iniettato come env |

## Checklist

- [ ] `.env` non è in git (`git check-ignore -v .env`)
- [ ] Nessun secret in log (vedi `LOGGING.md`)
- [ ] `Settings.safe_public_dict()` usato per diagnostica
- [ ] Produzione: `ENVIRONMENT=production` rifiuta secret deboli
- [ ] Docker Compose non stampa env con password nei log del container entrypoint

## Helper codice

- `app.core.secrets.mask_secret()` — maschera stringhe
- `app.core.secrets.mask_url_credentials()` — riduce `user:pass@host` a `user:***@host`
- `Settings.secret_key` / URL sensibili come `SecretStr`
