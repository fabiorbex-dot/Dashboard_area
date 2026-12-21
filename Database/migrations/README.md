# Migrazioni Alembic

Script e revisioni: `Database/alembic/` (config: `Database/alembic.ini`).

```powershell
.\Scripts\migrate.ps1
```

Revisioni attuali:

- `0001_initial` — tabelle `users`, `analysis_jobs`
- `0002_pdf` — campi `pdf_object_key`, `pdf_sha256`, `pdf_generated_at`
- `0003_evidence` — tabella `evidence_points` (on/off, no delete)

Ruoli SQL consigliati (least privilege):

- `dac_migrator` — DDL only in CI/CD migrate job
- `dac_api` — DML su tabelle applicative, niente DROP/CREATE
- `dac_worker` — DML limitato a jobs/results/storage metadata
