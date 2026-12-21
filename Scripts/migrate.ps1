# Apply Alembic migrations (uses DATABASE_URL from .env / environment)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$env:PYTHONPATH = "Backend;Engine;Workers;Cache;Storage;Database"
if (Test-Path .\.venv\Scripts\Activate.ps1) {
  .\.venv\Scripts\Activate.ps1
}
alembic -c Database/alembic.ini upgrade head
Write-Host "Migrations applied."
