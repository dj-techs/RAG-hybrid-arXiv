# Runbook — rag-prod

How to operate this thing.

## Local dev — first run

```bash
cp .env.example .env
# add ANTHROPIC_API_KEY=sk-ant-...
make build
make up
make migrate
make seed-tenant     # prints an API key — save it
make ingest-sample   # ~2 min
make seed-eval
make eval            # smoke (~2 min)
```

Open http://localhost:3000, paste your API key, ask a question.

## Deploy to Fly.io — first run

```bash
fly auth login
fly launch --config infra/fly/api.toml --no-deploy --copy-config --name rag-prod-api
fly launch --config infra/fly/worker.toml --no-deploy --copy-config --name rag-prod-worker
fly launch --config infra/fly/web.toml --no-deploy --copy-config --name rag-prod-web

fly pg create --name rag-prod-db --region ord --vm-size shared-cpu-1x --volume-size 10
fly pg attach rag-prod-db --app rag-prod-api
fly pg attach rag-prod-db --app rag-prod-worker

fly ext upstash:create --app rag-prod-api    # provisions REDIS_URL
fly ext upstash:create --app rag-prod-worker

fly secrets set ANTHROPIC_API_KEY=sk-ant-... -a rag-prod-api
fly secrets set ANTHROPIC_API_KEY=sk-ant-... -a rag-prod-worker

bash infra/scripts/deploy.sh
```

## Routine ops

| task | command |
|---|---|
| tail logs | `make logs` (local) · `fly logs -a rag-prod-api` (prod) |
| run migration | `make migrate` |
| roll back migration | `make migrate-down` |
| ingest more papers | `make ingest-arxiv QUERY="cat:cs.LG" MAX=5000` |
| run smoke eval | `make eval` |
| run full eval | `make eval-full` |
| run all tuning experiments | `bash infra/scripts/run_experiments.sh` |
| open psql | `make psql` |
| backup DB | `OUT_DIR=/var/backups bash infra/scripts/backup.sh` |
| smoke prod | `bash infra/scripts/smoke.sh https://api.example.com $API_KEY` |

## Rotating an API key

```sql
-- in psql (`make psql`)
UPDATE api_keys SET revoked_at = now() WHERE prefix = 'abcd1234';
```
Then issue a new one:
```bash
make exec-api  # then inside:
uv run rag tenant create --name default
```

## Cost ceiling

Each query writes `cost_usd` into `queries`. Daily cap script:

```sql
SELECT date_trunc('day', created_at) AS day, sum(cost_usd) AS spend_usd
FROM queries
WHERE created_at > now() - interval '30 days'
GROUP BY 1 ORDER BY 1 DESC;
```

If a tenant exceeds a budget, revoke their key (above) and email them.

## When eval CI fails

1. Open the uploaded `eval-report-<sha>` artifact from the failing run.
2. Find the lowest `judge_groundedness` example — that's almost always the cause.
3. If it's a corpus issue (the relevant paper isn't ingested), expand the corpus.
4. If it's a prompt regression, revert the change to `prompts.py` and rebaseline.
5. **Do not** lower the threshold to make CI green. Either fix the regression or, if intentional, update the threshold in `_default_thresholds()` *and* add a tuning-log entry justifying it.

## When ingestion is slow

- Check the worker container's HF cache is mounted (`hf_cache` volume in compose).
- BGE-M3 first-load is slow (~30s) — subsequent runs are warm.
- For >10k papers, scale `worker` count: `fly scale count 4 -a rag-prod-worker`.

## Disaster recovery

The DB is the source of truth.

1. Restore from the latest `ragprod_*.sql.gz`:
   ```bash
   gunzip -c ragprod_<stamp>.sql.gz | psql "$DATABASE_URL"
   ```
2. Re-run migrations to catch up: `make migrate`.
3. PDFs cached in `data/raw/arxiv/` are derivable — re-ingest if lost.
