"""GET /eval/runs — list eval runs; GET /eval/runs/{id} — detail."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import desc, select

from api.deps import CurrentTenantDep, DbSession
from api.errors import NotFoundError
from ragcore.db.models import EvalRun

router = APIRouter(prefix="/eval", tags=["eval"])


class EvalRunSummary(BaseModel):
    id: str
    config_hash: str
    metrics: dict[str, Any]
    n_examples: int
    duration_ms: int
    git_sha: str | None
    created_at: str


@router.get("/runs", response_model=list[EvalRunSummary])
async def list_runs(session: DbSession, _: CurrentTenantDep, limit: int = 25) -> list[EvalRunSummary]:
    rows = (
        await session.execute(select(EvalRun).order_by(desc(EvalRun.created_at)).limit(limit))
    ).scalars().all()
    return [
        EvalRunSummary(
            id=str(r.id),
            config_hash=r.config_hash,
            metrics=r.metrics,
            n_examples=r.n_examples,
            duration_ms=r.duration_ms,
            git_sha=r.git_sha,
            created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]


@router.get("/runs/{run_id}")
async def get_run(run_id: uuid.UUID, session: DbSession, _: CurrentTenantDep) -> dict[str, Any]:
    r = (await session.execute(select(EvalRun).where(EvalRun.id == run_id))).scalar_one_or_none()
    if r is None:
        raise NotFoundError(f"Eval run {run_id} not found")
    return {
        "id": str(r.id),
        "config_hash": r.config_hash,
        "config": r.config,
        "metrics": r.metrics,
        "per_example": r.per_example,
        "n_examples": r.n_examples,
        "duration_ms": r.duration_ms,
        "git_sha": r.git_sha,
        "created_at": r.created_at.isoformat(),
    }
