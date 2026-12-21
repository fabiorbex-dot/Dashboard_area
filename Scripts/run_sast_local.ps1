# Run local SAST checks (Windows PowerShell)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not $env:SECRET_KEY) {
  $env:SECRET_KEY = "local-dev-secret-key-32-characters!"
}
if (-not $env:BOOTSTRAP_ADMIN_PASSWORD) {
  $env:BOOTSTRAP_ADMIN_PASSWORD = "local-dev-admin-password-32chars!"
}
$env:PYTHONPATH = "Backend;Engine;Workers;Cache;Storage;Database"
$env:QUEUE_BACKEND = "memory"
$env:USE_LIVE_CONNECTORS = "false"
$env:RATE_LIMIT_PER_MINUTE = "10000"

if (Test-Path .\.venv\Scripts\Activate.ps1) {
  .\.venv\Scripts\Activate.ps1
}

python -m pip install -e ".[dev]"
ruff check Backend Engine Workers Cache Storage Database Tests Scripts
bandit -r Backend Engine Workers Cache Storage Database -c pyproject.toml -ll
pip-audit
pytest -q

Push-Location Frontend
try {
  npm ci
  npm audit --audit-level=high
  npm run build
}
finally {
  Pop-Location
}

Write-Host "SAST local checks completed (Semgrep: run in CI)."
