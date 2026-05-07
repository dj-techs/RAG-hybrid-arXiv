---
name: ingest-batch
description: Ingest a sized batch of arXiv papers safely. Use when the user wants to extend the corpus. Wraps the rag CLI with sane defaults, polls progress, and reports the delta.
allowed-tools: Bash, Read
---

# ingest-batch

A friendly wrapper around `rag ingest arxiv` plus progress + verification.

## Inputs

- `QUERY` — arXiv search query (e.g. `cat:cs.LG`, `au:Hinton`, `ti:flash AND ti:attention`)
- `MAX` — papers to fetch (default 50; cap 5000 unless explicitly authorized)

## Steps

1. Get current corpus size:
   ```bash
   make psql -- -c "SELECT count(*) FROM documents;"
   ```

2. Kick off ingestion via the API (preferred — uses the worker queue, doesn't tie up the user's terminal):
   ```bash
   curl -fsS http://localhost:8000/ingest/arxiv \
     -H "X-API-Key: $RAG_API_KEY" \
     -H "Content-Type: application/json" \
     -d "{\"query\": \"$QUERY\", \"max_results\": $MAX}"
   ```
   Note the returned `id`.

3. Poll progress (every 10s, max 5 min):
   ```bash
   curl -fsS http://localhost:8000/ingest/<id> -H "X-API-Key: $RAG_API_KEY" | jq
   ```

4. After completion, report:
   - new docs ingested (delta of `documents` count)
   - skipped (already present, content_hash dedupe)
   - failed (rare — investigate)

## Hard rules

- Never raise `MAX` above 5000 without explicit confirmation. arXiv's polite-use guidelines limit aggressive crawls.
- Don't use `make ingest-arxiv` (synchronous CLI) for batches > 200; use the API/worker so the operation is resumable.
- If the worker isn't running, halt and ask the operator to `docker compose up -d worker`.
