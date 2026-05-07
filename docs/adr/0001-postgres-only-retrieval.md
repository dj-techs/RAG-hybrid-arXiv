# ADR-0001 — Postgres-only retrieval (no Elasticsearch)

**Status:** accepted (2026-05-06)

## Context

Hybrid retrieval needs both lexical (BM25) and semantic (dense vector) search. The "obvious" deployment is Elasticsearch (or OpenSearch) for BM25 + a vector store like Qdrant/Weaviate/pgvector for dense. That's two stateful systems to operate, two indexes to keep in sync on writes, and two query paths to debug.

## Decision

Run a **single Postgres 16** instance with:
- `pgvector` for dense ANN (HNSW index on `chunks.embedding`)
- Built-in `tsvector` + `to_tsvector('english', content)` GIN index for lexical
- `pg_trgm` available for fuzzy expansion if needed later
- BM25-style scoring via `ts_rank_cd`

## Consequences

**Positive**
- One source of truth, one connection pool, one backup story.
- Atomic ingestion: chunk + embedding + lexical index in one transaction.
- The reranker absorbs the small quality gap between `ts_rank_cd` and true BM25.
- Cheap: a single VPS or Fly Postgres tier handles 100k–1M chunks comfortably.

**Negative**
- `ts_rank_cd` is not exactly BM25; corner cases (very long docs) can rank poorly.
  Mitigation: chunk-level retrieval keeps lengths uniform, and the reranker re-orders.
- Postgres FTS is single-language by `tsvector` config. Multilingual corpora would
  push us to a fork: ParadeDB (`pg_search`) or a separate index.

## Revisit if

- Corpora cross 10M chunks and dense ANN starts hitting HNSW build time limits.
- Multilingual content becomes important.
- A user reports a query class where the lexical results are clearly wrong despite the reranker.
