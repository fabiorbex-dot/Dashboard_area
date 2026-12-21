# Start FastAPI with .env loaded into process env (needed for bootstrap password).
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$env:PYTHONPATH = "Backend;Engine;Workers;Cache;Storage;Database"
if (Test-Path .\.venv\Scripts\Activate.ps1) {
  .\.venv\Scripts\Activate.ps1
}
if (Test-Path .\.env) {
  Get-Content .\.env | ForEach-Object {
    $line = $_.Trim()
    if (-not $line -or $line.StartsWith("#")) { return }
    $i = $line.IndexOf("=")
    if ($i -lt 1) { return }
    $name = $line.Substring(0, $i).Trim()
    $value = $line.Substring($i + 1).Trim()
    Set-Item -Path "Env:$name" -Value $value
  }
}
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
