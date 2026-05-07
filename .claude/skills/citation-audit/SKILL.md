---
name: citation-audit
description: Audit recent assistant answers from the queries table for ungrounded sentences or invalid citations. Use periodically (e.g. once a week) or after a generation prompt change.
allowed-tools: Bash, Read
---

# citation-audit

Find answers that snuck through `extract_and_validate` despite weak grounding.

## Run

```bash
make psql -- -c "
  SELECT
    id, left(question, 80) AS q,
    array_length(retrieved_ids, 1) AS n_chunks,
    citations->'items'->>0 IS NULL AS no_cites,
    left(answer, 200) AS a
  FROM queries
  WHERE created_at > now() - interval '7 days'
    AND (citations->'items')::text = '[]'
    AND answer NOT LIKE 'I don''t have enough information%'
  LIMIT 50;
"
```

Each row in the result is an answer that:
- claims to be a real answer (not the refusal text)
- but cites nothing valid

That's a contract violation — it means the `_should_refuse` gate didn't fire.

## Triage

For each:

1. Re-run the query through the orchestrator (`POST /query` or `rag retrieve debug`).
2. If reproducible → file a bug. The fix is usually:
   - prompt regression — escalate to `prompt-tuner`
   - threshold drift — propose raising `min_rerank_score`

## Hard rules

- Read-only. Don't `UPDATE`/`DELETE` the queries table.
- Don't share question/answer pairs with PII or that mention specific tenants in any external system.
