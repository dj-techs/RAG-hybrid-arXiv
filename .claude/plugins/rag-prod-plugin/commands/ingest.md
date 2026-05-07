---
description: Kick off an arXiv ingestion job through the worker queue.
argument-hint: "<arxiv-query> [max=N]"
---

Trigger an asynchronous arXiv ingestion job via the API. **Do not** use the synchronous CLI for batches > 200.

Steps:

1. Parse `$ARGUMENTS` into `query` and optional `max` (default 50, hard cap 5000).
2. Confirm the worker is healthy (`docker compose ps worker` or `fly status -a rag-prod-worker`).
3. POST to `/ingest/arxiv`.
4. Poll the returned job id every 10s and report progress until status ∈ {`completed`, `failed`}.
5. After completion, report:
   - new docs ingested
   - skipped (already present)
   - failed
   - total chunks / new embeddings

If `max` exceeds 5000, refuse and ask the operator to confirm the larger batch explicitly.
