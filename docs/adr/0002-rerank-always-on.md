# ADR-0002 — Cross-encoder reranking always on

**Status:** accepted (2026-05-06)

## Context

Cross-encoder rerankers (BGE-Reranker, Cohere Rerank) read the query and each candidate together, producing a much better relevance score than bi-encoder dense retrieval. The cost: ~50–200ms for top-20 candidates on CPU; cheap on GPU.

## Decision

Rerank on by default. The orchestrator runs `bge-reranker-v2-m3` over the top-`rerank_top_k` (default 20) candidates produced by RRF fusion.

Disabling rerank requires an explicit `use_rerank: false` in the config. The eval CI gate runs against the default config.

## Consequences

**Positive**
- Single biggest precision lever in the pipeline.
- Decouples retrieval from generation: retrieval can cast a wide net (top-60 BM25 + top-60 dense) because the reranker filters aggressively.
- The reranker's score becomes a clean refusal signal (`min_rerank_score`).

**Negative**
- ~200ms latency on CPU for top-20. Acceptable for chat (sub-2s end-to-end).
- Model download (~600 MB) and load time (~10s warm). Mitigation: container starts with the model in the image cache.

## Revisit if

- Latency budget tightens below 1s end-to-end.
- An equally good open reranker becomes available at a fraction of the cost.
