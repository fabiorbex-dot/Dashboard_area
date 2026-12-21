#!/usr/bin/env bash
# Logical backup of Postgres from Docker Compose (db service).
# Usage: POSTGRES_PASSWORD=... ./Scripts/backup_postgres.sh [outdir]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUTDIR="${1:-$ROOT/Storage/backups}"
mkdir -p "$OUTDIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
FILE="$OUTDIR/dac_${STAMP}.sql.gz"

: "${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD}"

docker compose -f "$ROOT/Infrastructure/docker-compose.yml" exec -T db \
  pg_dump -U dac_api -d dac --no-owner --no-acl \
  | gzip -c > "$FILE"

echo "Wrote $FILE"
ls -lh "$FILE"
