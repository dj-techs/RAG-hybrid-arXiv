"""``rag retrieve debug`` — side-by-side comparison of BM25 / dense / fused / reranked."""

from __future__ import annotations

import uuid

from rich.console import Console
from rich.table import Table
from sqlalchemy import select

from ragcore.db.models import Tenant
from ragcore.db.session import get_session_factory
from ragcore.retrieval.base import RetrievedChunk
from ragcore.retrieval.bm25 import BM25Retriever
from ragcore.retrieval.dense import DenseRetriever
from ragcore.retrieval.hybrid import HybridRetriever, RRFFuser
from ragcore.retrieval.rerank import CrossEncoderReranker

console = Console()


def _short(text: str, n: int = 90) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _print_table(label: str, rows: list[RetrievedChunk]) -> None:
    table = Table(title=label, show_lines=False)
    table.add_column("#", justify="right")
    table.add_column("score", justify="right")
    table.add_column("title")
    table.add_column("snippet")
    for r in rows:
        table.add_row(
            str(r.rank),
            f"{r.score:.3f}",
            _short(r.title or "", 40),
            _short(r.content, 120),
        )
    console.print(table)


async def debug_retrieve(query: str, *, top_k: int, tenant_name: str) -> None:
    factory = get_session_factory()
    async with factory() as session:
        tenant = (
            await session.execute(select(Tenant).where(Tenant.name == tenant_name))
        ).scalar_one_or_none()
        if tenant is None:
            console.print(f"[red]No tenant named {tenant_name!r}[/red]")
            return
        tid: uuid.UUID = tenant.id

        bm25 = BM25Retriever(session)
        dense = DenseRetriever(session)
        hybrid = HybridRetriever(bm25=bm25, dense=dense, fuser=RRFFuser())

        bm25_rows = await bm25.retrieve(query, tenant_id=tid, top_k=top_k)
        dense_rows = await dense.retrieve(query, tenant_id=tid, top_k=top_k)
        fused, _ = await hybrid.retrieve(query, tenant_id=tid, top_k=top_k)

        reranker = CrossEncoderReranker()
        reranked = await reranker.rerank(query, fused, top_k=top_k)

        _print_table("BM25", bm25_rows)
        _print_table("Dense", dense_rows)
        _print_table("RRF fused", fused)
        _print_table("Reranked (cross-encoder)", reranked)
