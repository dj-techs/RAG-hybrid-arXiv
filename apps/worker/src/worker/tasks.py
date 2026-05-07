"""arq worker — long-running ingestion + async eval jobs.

Boot with ``arq worker.tasks.WorkerSettings``. The container's CMD does this.
"""

from __future__ import annotations

import uuid
from typing import Any

from arq.connections import RedisSettings
from sqlalchemy import update

from ragcore.db.models import IngestJob
from ragcore.db.session import get_session_factory
from ragcore.ingest.pipeline import IngestPipeline
from ragcore.logging import configure_logging, get_logger
from ragcore.settings import get_settings

log = get_logger(__name__)


async def _set_status(job_id: uuid.UUID, status: str, *, progress: dict[str, Any] | None = None,
                      error: str | None = None) -> None:
    factory = get_session_factory()
    values: dict[str, Any] = {"status": status}
    if progress is not None:
        values["progress"] = progress
    if error is not None:
        values["error"] = error
    async with factory() as session:
        await session.execute(update(IngestJob).where(IngestJob.id == job_id).values(**values))
        await session.commit()


async def ingest_arxiv(ctx: dict[str, Any], *, job_id: str, tenant_id: str, query: str,
                       max_results: int) -> dict[str, Any]:
    jid = uuid.UUID(job_id)
    tid = uuid.UUID(tenant_id)
    log.info("worker.ingest.start", job_id=str(jid), tenant_id=str(tid), query=query, max=max_results)
    await _set_status(jid, "running", progress={"fetched": 0, "inserted": 0})
    try:
        pipeline = IngestPipeline(tenant_id=tid)

        async def _on_progress(stats):  # type: ignore[no-untyped-def]
            await _set_status(jid, "running", progress=stats.__dict__)

        stats = await pipeline.run_arxiv(query=query, max_results=max_results, on_progress=_on_progress)
        await _set_status(jid, "completed", progress=stats.__dict__)
        log.info("worker.ingest.done", job_id=str(jid), **stats.__dict__)
        return stats.__dict__
    except Exception as e:
        log.exception("worker.ingest.failed", job_id=str(jid))
        await _set_status(jid, "failed", error=str(e))
        raise


async def startup(ctx: dict[str, Any]) -> None:
    s = get_settings()
    configure_logging(level=s.api_log_level, json_logs=s.is_prod)
    log.info("worker.startup")


async def shutdown(ctx: dict[str, Any]) -> None:
    log.info("worker.shutdown")


class WorkerSettings:
    """arq settings."""

    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    functions = [ingest_arxiv]
    on_startup = startup
    on_shutdown = shutdown
    job_timeout = 60 * 60  # 1h
    keep_result = 60 * 60 * 24
    max_jobs = 4
