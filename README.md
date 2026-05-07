# rag-prod

Production-grade RAG over arXiv ML/AI papers.

Hybrid retrieval (BM25 + dense embeddings + cross-encoder reranking) on a pgvector backend, with a RAGAS+custom-judge evaluation pipeline gated in CI, FastAPI service, Next.js frontend, end-to-end traces, and a one-command deploy.

## Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2 async, asyncpg, arq
- **Storage:** Postgres 16 + pgvector + tsvector (BM25-style) + pg_trgm
- **Embeddings:** BGE-M3 (local) with Voyage / OpenAI as alternates
- **Rerank:** `BAAI/bge-reranker-v2-m3` cross-encoder
- **LLM:** Anthropic Claude (Sonnet 4.6 generation, Haiku 4.5 query rewrite & judge)
- **Eval:** RAGAS + custom LLM judge, P@k/R@k/MRR/nDCG, CI gate
- **Frontend:** Next.js 15 (App Router, RSC, streaming), Tailwind, shadcn/ui
- **Observability:** OpenTelemetry, Langfuse, Prometheus
- **Deploy:** Docker Compose locally, Fly.io (or Hetzner+Caddy) in prod

## Quick start

```bash
cp .env.example .env                  # add ANTHROPIC_API_KEY
make up                               # start postgres, redis, api, worker, web
make migrate                          # run alembic migrations
make ingest-sample                    # ingest a 50-paper sample (~2 min)
make eval                             # run the eval harness
```

Open <http://localhost:3000>.

## Layout

```
apps/
  api/      FastAPI service
  worker/   arq workers (ingestion, async eval)
  web/      Next.js 15 frontend
packages/
  ragcore/  pure-python lib (chunking, embed, retrieval, generate, eval)
data/
  eval/     versioned golden eval sets
  scripts/  corpus build scripts
infra/
  docker/   Dockerfiles + docker-compose.yml
  fly/      Fly.io configs per service
  scripts/  deploy.sh, backup.sh
docs/
  ARCHITECTURE.md
  RUNBOOK.md
  tuning-log.md   # before/after experiments
  adr/            # architecture decision records
.claude/
  skills/         # Claude Code skills for this repo
  agents/         # subagent definitions
  plugins/        # plugin manifests
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the system diagram and decisions, [docs/RUNBOOK.md](docs/RUNBOOK.md) for ops, and [docs/tuning-log.md](docs/tuning-log.md) for the before/after experiment results.

## License

MIT
