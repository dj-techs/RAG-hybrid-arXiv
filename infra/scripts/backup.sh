#!/usr/bin/env bash
# Logical pg_dump of the rag-prod DB to a timestamped file.
# Run from repo root. Designed to be invoked by cron on the deploy host.
set -euo pipefail

OUT_DIR=${OUT_DIR:-./backups}
mkdir -p "${OUT_DIR}"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT="${OUT_DIR}/ragprod_${STAMP}.sql.gz"

echo "Backing up DATABASE_URL → ${OUT}"
PGURL=${DATABASE_URL:-}
if [[ -z "${PGURL}" ]]; then
  echo "DATABASE_URL not set"
  exit 1
fi
# Strip the +asyncpg driver hint for pg_dump.
PGURL=${PGURL//+asyncpg/}

pg_dump --format=plain --no-owner --no-acl "${PGURL}" | gzip -9 > "${OUT}"
echo "Backup complete: ${OUT}"
echo "Pruning backups older than 14 days under ${OUT_DIR}"
find "${OUT_DIR}" -name "ragprod_*.sql.gz" -mtime +14 -delete
