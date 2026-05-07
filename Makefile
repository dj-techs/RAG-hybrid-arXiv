SHELL := /bin/bash
.DEFAULT_GOAL := help
COMPOSE := docker compose -f infra/docker/docker-compose.yml --env-file .env

.PHONY: help up down logs ps build rebuild migrate revision migrate-down \
        ingest-sample ingest-arxiv eval eval-smoke eval-full \
        test test-unit test-integration lint fmt typecheck check \
        shell-api shell-worker shell-db psql redis-cli \
        seed-tenant seed-eval clean

help:  ## Show this help.
	@awk 'BEGIN {FS = ":.*##"; printf "Targets:\n"} /^[a-zA-Z_-]+:.*##/ { printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

# ── Lifecycle ──────────────────────────────────────────────────────────
up:  ## Start all services (postgres, redis, api, worker, web).
	$(COMPOSE) up -d
	@echo "API: http://localhost:8000  ·  Web: http://localhost:3000  ·  Docs: http://localhost:8000/docs"

down:  ## Stop all services.
	$(COMPOSE) down

logs:  ## Tail logs from all services (Ctrl-C to exit).
	$(COMPOSE) logs -f --tail=100

ps:  ## List service status.
	$(COMPOSE) ps

build:  ## Build all docker images.
	$(COMPOSE) build

rebuild:  ## Force rebuild all images (no cache).
	$(COMPOSE) build --no-cache

# ── DB ─────────────────────────────────────────────────────────────────
migrate:  ## Run all pending alembic migrations.
	$(COMPOSE) exec api uv run alembic -c packages/ragcore/alembic.ini upgrade head

migrate-down:  ## Roll back one migration.
	$(COMPOSE) exec api uv run alembic -c packages/ragcore/alembic.ini downgrade -1

revision:  ## Autogenerate a new alembic revision. MSG="add x".
	$(COMPOSE) exec api uv run alembic -c packages/ragcore/alembic.ini revision --autogenerate -m "$(MSG)"

psql:  ## Open psql in the running postgres container.
	$(COMPOSE) exec postgres psql -U $${POSTGRES_USER:-rag} -d $${POSTGRES_DB:-ragprod}

redis-cli:  ## Open redis-cli.
	$(COMPOSE) exec redis redis-cli

# ── Data ───────────────────────────────────────────────────────────────
seed-tenant:  ## Create a default tenant + API key (prints the key once).
	$(COMPOSE) exec api uv run rag tenant create --name default

seed-eval:  ## Load the bundled golden eval set into the DB.
	$(COMPOSE) exec api uv run rag eval load data/eval/golden_v1.jsonl

ingest-sample:  ## Ingest 50 arXiv cs.LG papers (~2 min, idempotent).
	$(COMPOSE) exec worker uv run rag ingest arxiv --query "cat:cs.LG" --max 50

ingest-arxiv:  ## Ingest a larger arXiv batch. QUERY="cat:cs.LG" MAX=5000.
	$(COMPOSE) exec worker uv run rag ingest arxiv --query "$(QUERY)" --max $(MAX)

# ── Eval ───────────────────────────────────────────────────────────────
eval: eval-smoke  ## Alias for eval-smoke (CI default).

eval-smoke:  ## 25-example smoke eval (~2 min). Used by CI gate.
	$(COMPOSE) exec api uv run rag eval run --subset smoke --config configs/baseline.yaml

eval-full:  ## Full 100-example nightly eval (~10 min).
	$(COMPOSE) exec api uv run rag eval run --subset full --config configs/baseline.yaml

# ── Quality gates ──────────────────────────────────────────────────────
test:  ## Run all tests (unit + integration).
	$(COMPOSE) exec api uv run pytest

test-unit:  ## Run unit tests only.
	$(COMPOSE) exec api uv run pytest -m "not integration and not slow"

test-integration:  ## Run integration tests (require live db+redis).
	$(COMPOSE) exec api uv run pytest -m integration

lint:  ## ruff check.
	uv run ruff check .

fmt:  ## ruff format + import sort.
	uv run ruff format .
	uv run ruff check --fix .

typecheck:  ## mypy strict on packages/ragcore + apps.
	uv run mypy packages/ragcore/src apps/api/src apps/worker/src

check: lint typecheck test-unit  ## Run all quick gates.

# ── Dev helpers ────────────────────────────────────────────────────────
shell-api:
	$(COMPOSE) exec api bash
shell-worker:
	$(COMPOSE) exec worker bash
shell-db:
	$(COMPOSE) exec postgres bash

clean:  ## Stop services and DELETE volumes (destructive).
	$(COMPOSE) down -v
