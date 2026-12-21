# Threat model (STRIDE sintetico)

Ambito: API Backend, Workers, Storage, upload EGMS, proxy verso Planetary Computer / Open-Meteo.

## Asset critici

- Credenziali e JWT
- AOI e report di enti pubblici / privati
- Object storage (GeoTIFF, CSV EGMS, PDF)
- Chiavi verso servizi esterni (se presenti)

## Minacce e mitigações

| ID | Minaccia | Mitigazione |
|----|----------|-------------|
| T1 | SSRF via URL tile/STAC costruiti dal client | Proxy server-side; allowlist host/scheme; niente URL arbitrari dall’utente |
| T2 | Path traversal su Storage/Cache | `safe_join` con root fisso; reject `..` e symlink escape |
| T3 | Upload maligni (polyglot TIFF/CSV) | Limite size, magic bytes, estensioni allowlist, parsing in worker isolato |
| T4 | Injection SQL/NoSQL | SQLAlchemy/parametri; niente f-string SQL |
| T5 | XSS nel PDF/report | Template server-side; escape testo; niente HTML utente grezzo |
| T6 | Privilege escalation tra tenant | `tenant_id` su ogni query; RBAC su endpoint |
| T7 | Secret leakage | Env/secret manager; `SecretStr`; redaction log; no Authorization/body auth nei log |
| T8 | DoS su job EO costosi | Rate limit, quota job/utente, timeout worker, area AOI max |
| T9 | Deserializzazione insicura | Vietato `pickle`/`yaml.load`; JSON schema-bound |
| T10 | Token theft | HTTPS only, cookie Secure/HttpOnly se cookie, JWT short TTL, refresh rotation |

## Assunzioni

- Deploy dietro TLS terminato (reverse proxy).
- Reti interne DB/Redis non esposte pubblicamente.
- Le evidenze sono **screening**, non certificazione ufficiale.
