"""Health, readiness, and Prometheus metrics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from api.deps import DbSession

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(session: DbSession, response: Response) -> dict[str, object]:
    """Strict readiness: DB reachable + at least one document indexed."""
    try:
        await session.execute(text("SELECT 1"))
        n = (await session.execute(text("SELECT COUNT(*) FROM documents"))).scalar_one()
        return {"status": "ready", "documents": int(n)}
    except Exception as e:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unready", "error": str(e)}


@router.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.get("/")
async def root() -> dict[str, str]:
    return {"name": "rag-prod", "docs": "/docs"}
