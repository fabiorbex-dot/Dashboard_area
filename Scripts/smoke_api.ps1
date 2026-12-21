# Smoke go-live against a running API (+ worker).
# Usage: $env:SMOKE_PASSWORD="..."; .\Scripts\smoke_api.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$env:PYTHONPATH = "Backend;Engine;Workers;Cache;Storage;Database"
if (Test-Path .\.venv\Scripts\Activate.ps1) {
  .\.venv\Scripts\Activate.ps1
}
python Scripts/smoke_api.py @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
