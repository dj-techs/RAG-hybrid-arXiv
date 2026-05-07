---
name: retrieval-debug
description: Side-by-side compare every retrieval stage (BM25, dense, RRF fused, reranked) for a specific query. Use when a query returns a wrong answer or the user wonders "what did the retriever even pick?".
allowed-tools: Bash, Read
---

# retrieval-debug

Show the user exactly what each retrieval stage produced for a given query.

## Run

```bash
uv run rag retrieve debug "<the query>" -k 10
```

The CLI prints four tables:

1. **BM25** — top-k by `ts_rank_cd`
2. **Dense** — top-k by cosine similarity
3. **RRF fused** — combined ranking
4. **Reranked** — final ranked output (cross-encoder)

## Read the tables

- If the *correct* chunk is in BM25/Dense but missing from RRF or rerank → fusion or threshold issue.
- If it's missing from BM25 *and* Dense → retrieval is failing; corpus gap or query phrasing.
- If it's in rerank but not at #1 → score margin issue; tighten `min_rerank_score` or increase `rerank_top_k`.

## Suggest

End with one of:

- "Looks fine — retrieval is doing its job; ask `prompt-tuner` if the generation is still wrong."
- "Retrieval miss — try `corpus-curator` to ingest <category>."
- "Threshold issue — try `min_rerank_score=<X>` in `configs/experiment_<name>.yaml`."

## Hard rules

- Don't run the eval to investigate one query.
- Don't propose changes to `baseline.yaml`. Always create an experimental config.
