# Architecture

## System diagram

```
┌──────────────────────────────────────────────────────────────────────┐
│                      Next.js 15 frontend (Vercel/Fly)                 │
│   chat UI · streaming · citations · feedback · admin/eval dashboard   │
└────────────────────────────┬─────────────────────────────────────────┘
                             │ HTTPS (SSE for streaming)
┌────────────────────────────▼─────────────────────────────────────────┐
│                   FastAPI gateway (uvicorn + gunicorn)                │
│   auth · rate-limit · request-id · OpenTelemetry · OpenAPI · CORS     │
└────┬───────────────────┬───────────────────┬───────────────────┬─────┘
     │                   │                   │                   │
┌────▼─────┐      ┌──────▼──────┐     ┌──────▼──────┐     ┌──────▼──────┐
│ /ingest  │      │  /query     │     │  /eval      │     │ /feedback   │
│  enqueue │      │  pipeline   │     │  run-or-get │     │  store      │
└────┬─────┘      └──────┬──────┘     └──────┬──────┘     └──────┬──────┘
     │                   │                   │                   │
     │            ┌──────▼─────────────────────────────┐         │
     │            │     RAG Orchestrator (ragcore)     │         │
     │            │ ┌─────────────────────────────┐    │         │
     │            │ │ 1. Query understand          │    │         │
     │            │ │ 2. Retrieve (BM25 + dense)   │    │         │
     │            │ │ 3. Fuse (RRF)                │    │         │
     │            │ │ 4. Rerank (bge-reranker)     │    │         │
     │            │ │ 5. Parent expand             │    │         │
     │            │ │ 6. Generate + cite           │    │         │
     │            │ │ 7. Validate citations        │    │         │
     │            │ └─────────────────────────────┘    │         │
     │            └─────┬───────────────────────┬──────┘         │
     │                  │                       │                │
┌────▼─────┐    ┌───────▼──────┐        ┌───────▼──────┐  ┌──────▼──────┐
│  arq     │    │  Postgres 16 │        │   Anthropic  │  │   Langfuse  │
│  workers │    │  + pgvector  │        │   (Claude)   │  │  (traces)   │
│  (ingest)│    │  + tsvector  │        │              │  │             │
└────┬─────┘    └──────────────┘        └──────────────┘  └─────────────┘
     │                  ▲
     │                  │
┌────▼──────────────────┴──────────────────────────────────────────┐
│ Ingestion pipeline (worker processes)                            │
│  arXiv fetch → docling parse → hierarchical chunk                │
│  → BGE-M3 embed (batched, GPU-aware)                             │
│  → idempotent upsert by content_hash                             │
└──────────────────────────────────────────────────────────────────┘
```

## Why this shape

- **One Postgres for both indexes (pgvector + tsvector).** Avoids the operational
  cost of running Elasticsearch alongside Postgres. `ts_rank_cd` approximates BM25
  well enough that the cross-encoder reranker can absorb the gap. See
  [ADR-0001](adr/0001-postgres-only-retrieval.md).
- **arq** instead of Celery: leaner, async-native, fits the FastAPI mental model.
- **Cross-encoder rerank is non-negotiable.** Almost every published "good RAG"
  pipeline ranks rerank as the single biggest precision lift. We default it on
  and gate disabling it behind an explicit ablation config.
- **HyDE is gated off by default.** It adds a Haiku call (~150-250ms) and only
  pays off on synthesis questions. The tuning log quantifies its impact.
- **Hierarchical (parent/child) chunking.** Children are the *retrieval* unit
  (precision); parents are the *context* unit (recall). The DB stores both.
- **Citation enforcement is part of the contract.** Every `[N]` is validated
  against the actual retrieved set before the answer is returned. Ungrounded
  answers are converted to a refusal.
- **Eval is a CI gate, not a notebook.** The `eval-gate` workflow blocks PRs that
  regress `p_at_5`, `judge_groundedness`, or `judge_citation_correct`.

## Data flow per query

1. Client POSTs `/query/stream` with `X-API-Key` and a question.
2. Middleware: rate-limit (token bucket in Redis), request ID assigned, auth via argon2-hashed API key.
3. Orchestrator (in `ragcore/generate/orchestrator.py`):
   - **Understand:** Haiku rewrites the query (≤120 tokens out). HyDE optional.
   - **Retrieve:** BM25 + dense in parallel, each top-60 candidates.
   - **Fuse:** RRF (`k=60`) into a single ranked list.
   - **Rerank:** cross-encoder on top-20, keep top-8.
   - **Expand:** swap each child's `content` for its parent's content (no new lookup if `use_parent_expand=false`).
   - **Generate:** Sonnet streaming. System prompt is cached. Each context item is numbered; the model must cite via `[N]`.
   - **Validate:** parse citations, drop invalid `[N]` tokens, flag uncited factual sentences. If no valid citations, refuse.
4. Tokens stream over SSE: `meta` (citations available) → `token`* → `done` (final summary).
5. The full record is persisted to `queries` with latency-by-stage and cost.

## Schema highlights

`chunks.content_tsv` is a `GENERATED ALWAYS AS (to_tsvector('english', content)) STORED` column; the GIN index on it powers BM25-style search. `chunks.embedding` is `VECTOR(1024)` with an HNSW cosine index. Both are populated at ingest time.

`queries.config_hash` lets us slice metrics by retrieval config in production traffic — useful for shadow-testing a new prompt or model.

## Decision records

- [ADR-0001 — Postgres-only retrieval (no Elasticsearch)](adr/0001-postgres-only-retrieval.md)
- [ADR-0002 — Cross-encoder reranking always on](adr/0002-rerank-always-on.md)
- [ADR-0003 — Strict citation contract & refusal policy](adr/0003-citation-contract.md)
