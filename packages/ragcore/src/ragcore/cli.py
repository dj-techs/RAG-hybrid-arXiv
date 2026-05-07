"""``rag`` CLI — operator-facing entrypoints for ingestion, eval, and tenant ops.

Designed to be safe to run from inside or outside the docker container; it always
reads config from env vars and the same settings module the API uses.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import uuid
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from ragcore.logging import configure_logging, get_logger
from ragcore.settings import get_settings

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    rich_markup_mode="rich",
    help="rag-prod operator CLI",
)
ingest_app = typer.Typer(no_args_is_help=True, help="Ingest documents into the corpus.")
eval_app = typer.Typer(no_args_is_help=True, help="Run the evaluation harness.")
tenant_app = typer.Typer(no_args_is_help=True, help="Manage tenants + API keys.")
retrieve_app = typer.Typer(no_args_is_help=True, help="Debug retrieval interactively.")

app.add_typer(ingest_app, name="ingest")
app.add_typer(eval_app, name="eval")
app.add_typer(tenant_app, name="tenant")
app.add_typer(retrieve_app, name="retrieve")

console = Console()
log = get_logger(__name__)


@app.callback()
def _root(
    log_level: str = typer.Option("INFO", help="DEBUG/INFO/WARNING/ERROR"),
    json_logs: bool = typer.Option(False, help="Emit JSON logs."),
) -> None:
    configure_logging(level=log_level, json_logs=json_logs)


# ── ingest ─────────────────────────────────────────────────────────────
@ingest_app.command("arxiv")
def ingest_arxiv(
    query: str = typer.Option("cat:cs.LG", help="arXiv search query"),
    max_results: int = typer.Option(50, "--max", help="max papers to fetch"),
    tenant: str = typer.Option("default", help="tenant name"),
) -> None:
    from ragcore.ingest.pipeline import run_arxiv_ingest

    asyncio.run(run_arxiv_ingest(query=query, max_results=max_results, tenant_name=tenant))


# ── retrieve (debug) ───────────────────────────────────────────────────
@retrieve_app.command("debug")
def retrieve_debug(
    q: str = typer.Argument(..., help="query string"),
    top_k: int = typer.Option(10, "-k", help="top k from each retriever"),
    tenant: str = typer.Option("default", help="tenant name"),
) -> None:
    from ragcore.retrieval.cli import debug_retrieve

    asyncio.run(debug_retrieve(query=q, top_k=top_k, tenant_name=tenant))


# ── eval ───────────────────────────────────────────────────────────────
@eval_app.command("load")
def eval_load(path: Path) -> None:
    """Load a JSONL eval set into the eval_examples table."""
    from ragcore.eval.harness import load_eval_set

    n = asyncio.run(load_eval_set(path))
    console.print(f"[green]Loaded {n} examples from {path}[/green]")


@eval_app.command("run")
def eval_run(
    config: Path = typer.Option(Path("configs/baseline.yaml"), help="config yaml"),
    subset: str = typer.Option("smoke", help="smoke|full|<tag>"),
    threshold: float | None = typer.Option(None, help="fail if any tracked metric < threshold"),
    tenant: str = typer.Option("default", help="tenant name"),
) -> None:
    """Run the eval harness against the loaded eval set; persist + print metrics."""
    from ragcore.eval.harness import run_eval

    summary = asyncio.run(
        run_eval(config_path=config, subset=subset, threshold=threshold, tenant_name=tenant)
    )

    table = Table(title=f"Eval run · subset={subset} · n={summary.n_examples}")
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    for k, v in summary.metrics.items():
        table.add_row(k, f"{v:.4f}" if isinstance(v, float) else str(v))
    console.print(table)
    console.print(f"[dim]run_id={summary.run_id}  config_hash={summary.config_hash}[/dim]")

    if not summary.passed:
        console.print(f"[red]FAIL[/red]: {summary.fail_reason}")
        raise typer.Exit(code=1)


# ── tenant ─────────────────────────────────────────────────────────────
@tenant_app.command("create")
def tenant_create(name: str = typer.Option(..., help="tenant name")) -> None:
    """Create a tenant + API key. Prints the key ONCE — store it now."""
    async def _run() -> tuple[str, str]:
        from argon2 import PasswordHasher
        from sqlalchemy import select

        from ragcore.db.models import ApiKey, Tenant
        from ragcore.db.session import get_session_factory

        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(select(Tenant).where(Tenant.name == name))
            ).scalar_one_or_none()
            if row is None:
                row = Tenant(id=uuid.uuid4(), name=name)
                session.add(row)
                await session.flush()
            prefix = secrets.token_hex(4)  # 8 chars
            secret = secrets.token_urlsafe(32)
            full_key = f"{prefix}.{secret}"
            hasher = PasswordHasher()
            session.add(
                ApiKey(
                    id=uuid.uuid4(),
                    tenant_id=row.id,
                    hashed_key=hasher.hash(full_key),
                    prefix=prefix,
                    scopes=["query", "ingest", "eval"],
                )
            )
            await session.commit()
            return str(row.id), full_key

    tid, key = asyncio.run(_run())
    console.print(f"[bold green]tenant[/bold green] id={tid} name={name}")
    console.print(f"[bold yellow]API key (store now — not retrievable):[/bold yellow] {key}")


# ── version ────────────────────────────────────────────────────────────
@app.command()
def version() -> None:
    """Print version + key settings."""
    s = get_settings()
    console.print_json(
        json.dumps(
            {
                "ragcore": __import__("ragcore").__version__,
                "env": s.api_env,
                "embedding_model": s.embedding_model,
                "reranker_model": s.reranker_model,
                "llm_generation": s.llm_model_generation,
            }
        )
    )


if __name__ == "__main__":
    app()
