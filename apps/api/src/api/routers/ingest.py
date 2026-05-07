"""POST /ingest/arxiv — enqueues an ingestion job; GET /ingest/{id} — status."""

from __future__ import annotations

import uuid

from arq.connections import ArqRedis, create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from api.deps import CurrentTenantDep, DbSession
from api.errors import NotFoundError
from ragcore.db.models import IngestJob
from ragcore.settings import get_settings

router = APIRouter(prefix="/ingest", tags=["ingest"])

_redis_pool: ArqRedis | None = None


async def _get_pool() -> ArqRedis:
    global _redis_pool
    if _redis_pool is None:
        settings = RedisSettings.from_dsn(get_settings().redis_url)
        _redis_pool = await create_pool(settings)
    return _redis_pool


class ArxivIngestRequest(BaseModel):
    query: str = Field(default="cat:cs.LG", description="arXiv search query")
    max_results: int = Field(default=50, ge=1, le=10_000)


class IngestJobResponse(BaseModel):
    id: str
    status: str
    progress: dict[str, object]
    error: str | None = None


@router.post("/arxiv", response_model=IngestJobResponse, status_code=202)
async def ingest_arxiv(
    body: ArxivIngestRequest, session: DbSession, tenant: CurrentTenantDep
) -> IngestJobResponse:
    job = IngestJob(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        source="arxiv",
        spec={"query": body.query, "max_results": body.max_results},
        status="pending",
    )
    session.add(job)
    await session.commit()

    pool = await _get_pool()
    await pool.enqueue_job(
        "ingest_arxiv",
        job_id=str(job.id),
        tenant_id=str(tenant.id),
        query=body.query,
        max_results=body.max_results,
    )

    return IngestJobResponse(
        id=str(job.id), status=job.status, progress=job.progress or {}, error=job.error
    )


@router.get("/{job_id}", response_model=IngestJobResponse)
async def ingest_status(
    job_id: uuid.UUID, session: DbSession, tenant: CurrentTenantDep
) -> IngestJobResponse:
    row = (
        await session.execute(
            select(IngestJob).where(IngestJob.id == job_id, IngestJob.tenant_id == tenant.id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(f"Job {job_id} not found")
    return IngestJobResponse(
        id=str(row.id), status=row.status, progress=row.progress or {}, error=row.error
    )
