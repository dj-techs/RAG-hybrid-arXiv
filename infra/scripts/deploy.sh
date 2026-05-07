#!/usr/bin/env bash
# One-shot deploy to Fly.io. Idempotent. Run from repo root.
#
# Prereqs:
#   * `flyctl` installed and authed (fly auth login)
#   * Fly Postgres app `rag-prod-db` created (one-time):  fly pg create --name rag-prod-db
#   * Upstash Redis attached:                              fly ext upstash:create --service rag-prod-api
#   * Secrets set on rag-prod-api:                         fly secrets set ANTHROPIC_API_KEY=...

set -euo pipefail

APPS=("rag-prod-api" "rag-prod-worker" "rag-prod-web")
TOMLS=("infra/fly/api.toml" "infra/fly/worker.toml" "infra/fly/web.toml")

GIT_SHA=$(git rev-parse --short HEAD 2>/dev/null || echo "unknown")
echo "Deploying GIT_SHA=${GIT_SHA}"

# 1. API + Worker share the same Python image; deploy them in order.
for i in "${!APPS[@]}"; do
  app="${APPS[$i]}"
  toml="${TOMLS[$i]}"
  echo "── deploy ${app} (${toml})"
  flyctl deploy --config "${toml}" --app "${app}" \
    --build-arg GIT_SHA="${GIT_SHA}" \
    --strategy rolling \
    --remote-only
done

# 2. Run migrations from the API container (the freshly deployed one).
echo "── alembic upgrade head"
flyctl ssh console --app rag-prod-api -C "uv run alembic -c packages/ragcore/alembic.ini upgrade head"

# 3. Smoke test against prod.
echo "── smoke test"
URL=$(flyctl status --app rag-prod-api --json | jq -r '.Hostname')
curl -fsS "https://${URL}/health"
echo
echo "Deployed. https://${URL}"
