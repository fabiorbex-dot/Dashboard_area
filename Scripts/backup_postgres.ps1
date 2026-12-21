# Logical backup of Postgres from Docker Compose (db service).
# Usage: .\Scripts\backup_postgres.ps1 [-OutDir path]
param(
  [string]$OutDir = ""
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $Root "Storage\backups" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
if (-not $env:POSTGRES_PASSWORD) {
  throw "Set POSTGRES_PASSWORD"
}
$Stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$File = Join-Path $OutDir "dac_$Stamp.sql"
docker compose -f (Join-Path $Root "Infrastructure\docker-compose.yml") exec -T db `
  pg_dump -U dac_api -d dac --no-owner --no-acl | Set-Content -Path $File -Encoding utf8
Write-Host "Wrote $File"
Get-Item $File | Format-List FullName, Length, LastWriteTime
