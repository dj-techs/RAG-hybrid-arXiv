# CLAUDE.md — repo-level context for Claude Code

This file is read automatically when Claude Code is invoked inside this repository. Keep it short and specific. **Do not** put per-task notes here — those belong in PR descriptions or the tuning log.

## What this is

`rag-prod` is a production-grade RAG system over arXiv ML/AI papers. It ships:

- `apps/api/` — FastAPI gateway (auth, rate-limit, OpenAPI, SSE streaming)
- `apps/worker/` — arq workers (ingestion, async eval)
- `apps/web/` — Next.js 15 frontend
- `packages/ragcore/` — pure-python RAG library, **the source of truth** for ingestion, retrieval, generation, and evaluation
- `data/eval/` — versioned golden eval sets (treat as immutable)
- `configs/` — eval configs (one per tuning experiment); `baseline.yaml` is the anchor

## Hard rules

1. **Never edit `data/eval/golden_v*.jsonl` in place.** Create `golden_v(N+1).jsonl` for incompatible changes.
2. **Never lower the eval thresholds in `_default_thresholds()` to make CI green.** Either fix the regression or explicitly justify the new threshold in `docs/tuning-log.md`.
3. **Never bypass the citation contract.** All facts must be `[N]`-cited; the orchestrator's `_should_refuse` is the load-bearing gate.
4. **Never put secrets in code, configs, or commit messages.** Use `.env` (gitignored) and Fly secrets.
5. **Migrations must be additive on `main`.** Destructive changes go behind a two-step migration so prod can roll back without data loss.
6. **Don't add a second vector store or BM25 backend.** ADR-0001 says we use Postgres only; revisit ADR-0001 first.

## Code conventions

- Python 3.12, ruff + mypy strict on `packages/ragcore/src` and `apps/*/src`.
- All new public APIs in `ragcore` need a docstring. Don't add comments that just restate the code.
- Async everywhere (FastAPI, SQLAlchemy 2 async, asyncpg). Sync code only inside `asyncio.to_thread`.
- Models go in `packages/ragcore/src/ragcore/db/models.py`; if you add a column or table, generate a migration with `make revision MSG=...` and review it.
- Settings: only `ragcore.settings.get_settings()`. Nothing else reads `os.environ` directly.

## How to run things

| task | command |
|---|---|
| start everything | `make up` |
| run unit tests | `make test-unit` |
| run smoke eval (gate) | `make eval` |
| run a tuning experiment | `uv run rag eval run --config configs/<exp>.yaml --subset full` |
| debug retrieval | `uv run rag retrieve debug "<query>" -k 10` |
| open psql | `make psql` |

## Where to make changes

- **Want to change the prompt?** Edit `packages/ragcore/src/ragcore/generate/prompts.py`. Bump `PROMPT_VERSION`. CI will gate the change against the eval set.
- **Want a new retrieval ablation?** Add `configs/experiment_<name>.yaml`, run `bash infra/scripts/run_experiments.sh`, append a section to `docs/tuning-log.md`.
- **Want to add a metric?** Add it to `ragcore/eval/metrics.py` and wire it in `harness.py`'s aggregation block. Don't break old `eval_runs` rows — make the addition backwards-compatible.
- **Need a new schema column?** `make revision MSG="add x to chunks"`, edit the autogen, then `make migrate`.

## Before you commit

```bash
make check        # lint + typecheck + unit tests
```

For changes touching retrieval, generation, prompts, or chunking, also:

```bash
make eval         # smoke eval (~2 min)
```

If the smoke eval regresses, **don't ship**. Investigate via the report under `docs/eval-reports/<run_id>.md`.

## Pointers

- Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Operations: [docs/RUNBOOK.md](docs/RUNBOOK.md)
- Decisions: [docs/adr/](docs/adr/)
- Tuning history: [docs/tuning-log.md](docs/tuning-log.md)
