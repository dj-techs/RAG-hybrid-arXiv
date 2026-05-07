"""Admin endpoints: stats, recent queries, eval-candidate queue."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import Float, cast, desc, func, select

from api.deps import CurrentTenantDep, DbSession
from ragcore.db.models import Chunk, Document, Feedback, Query

router = APIRouter(prefix="/admin", tags=["admin"])


class Stats(BaseModel):
    documents: int
    chunks: int
    queries_24h: int
    avg_latency_ms_24h: float | None
    feedback_positive: int
    feedback_negative: int


@router.get("/stats", response_model=Stats)
async def stats(session: DbSession, tenant: CurrentTenantDep) -> Stats:
    docs = (
        await session.execute(select(func.count()).select_from(Document).where(Document.tenant_id == tenant.id))
    ).scalar_one()
    chunks = (
        await session.execute(select(func.count()).select_from(Chunk).where(Chunk.tenant_id == tenant.id))
    ).scalar_one()
    since = datetime.now(UTC) - timedelta(hours=24)
    q24 = (
        await session.execute(
            select(func.count()).select_from(Query).where(
                Query.tenant_id == tenant.id, Query.created_at > since
            )
        )
    ).scalar_one()
    avg_lat = (
        await session.execute(
            select(func.avg(cast(Query.latency_ms["total_ms"].astext, Float))).where(
                Query.tenant_id == tenant.id, Query.created_at > since
            )
        )
    ).scalar_one()
    pos = (
        await session.execute(
            select(func.count()).select_from(Feedback).join(Query, Feedback.query_id == Query.id).where(
                Query.tenant_id == tenant.id, Feedback.rating > 0
            )
        )
    ).scalar_one()
    neg = (
        await session.execute(
            select(func.count()).select_from(Feedback).join(Query, Feedback.query_id == Query.id).where(
                Query.tenant_id == tenant.id, Feedback.rating < 0
            )
        )
    ).scalar_one()

    return Stats(
        documents=int(docs),
        chunks=int(chunks),
        queries_24h=int(q24),
        avg_latency_ms_24h=float(avg_lat) if avg_lat is not None else None,
        feedback_positive=int(pos),
        feedback_negative=int(neg),
    )


@router.get("/queries/recent")
async def recent_queries(
    session: DbSession, tenant: CurrentTenantDep, limit: int = 50
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(Query).where(Query.tenant_id == tenant.id).order_by(desc(Query.created_at)).limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "question": r.question,
            "answer": (r.answer or "")[:200],
            "latency_ms": r.latency_ms,
            "cost_usd": float(r.cost_usd) if r.cost_usd else None,
            "config_hash": r.config_hash,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
