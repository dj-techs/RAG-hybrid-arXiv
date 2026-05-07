#!/usr/bin/env bash
# Smoke test against a deployed API. Usage: ./smoke.sh https://your-api.fly.dev API_KEY
set -euo pipefail

URL=${1:?usage: smoke.sh URL API_KEY}
KEY=${2:?usage: smoke.sh URL API_KEY}

echo "→ /health"
curl -fsS "${URL}/health" | head -c 200; echo

echo "→ /ready"
curl -fsS "${URL}/ready" | head -c 200; echo

echo "→ /query (canary)"
curl -fsS "${URL}/query" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: ${KEY}" \
  -d '{"question": "What is multi-head attention?"}' | head -c 600
echo
echo "OK"
