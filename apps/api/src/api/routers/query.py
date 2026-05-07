"""POST /query — synchronous JSON; POST /query/stream — SSE streaming."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from api.deps import CurrentTenantDep, DbSession
from api.errors import GenerationError
from ragcore.db.models import Query
from ragcore.generate.orchestrator import RagOrchestrator, RetrievalConfig
from ragcore.logging import get_logger

router = APIRouter(prefix="/query", tags=["query"])
log = get_logger(__name__)


class QueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=50)
    use_hyde: bool | None = None
    use_rerank: bool | None = None
    debug: bool = False
    history: list[dict[str, str]] = Field(default_factory=list)


class Citation(BaseModel):
    n: int
    chunk_id: str
    document_id: str
    title: str | None = None
    section_path: list[str] = []
    snippet: str
    score: float


class QueryResponse(BaseModel):
    query_id: str
    answer: str
    citations: list[Citation]
    refused: bool = False
    latency_ms: dict[str, float]
    debug: dict[str, Any] | None = None


def _build_config(body: QueryRequest) -> RetrievalConfig:
    return RetrievalConfig.default().with_overrides(
        top_k=body.top_k,
        use_hyde=body.use_hyde,
        use_rerank=body.use_rerank,
    )


@router.post("", response_model=QueryResponse)
async def query_sync(
    body: QueryRequest,
    request: Request,
    session: DbSession,
    tenant: CurrentTenantDep,
) -> QueryResponse:
    cfg = _build_config(body)
    orch = RagOrchestrator(session=session, tenant_id=tenant.id, config=cfg)
    try:
        result = await orch.answer(body.question, history=body.history, debug=body.debug)
    except Exception as e:
        log.exception("query.failed")
        raise GenerationError(f"Query failed: {e}") from e

    qid = uuid.uuid4()
    session.add(
        Query(
            id=qid,
            tenant_id=tenant.id,
            question=body.question,
            rewritten=result.rewritten,
            retrieved_ids=[str(c.chunk_id) for c in result.citations],
            answer=result.answer,
            citations={"items": [c.model_dump(mode="json") for c in result.citations]},
            latency_ms=result.latency_ms,
            cost_usd=result.cost_usd,
            trace_id=getattr(request.state, "request_id", None),
            config_hash=cfg.hash(),
        )
    )
    await session.commit()

    return QueryResponse(
        query_id=str(qid),
        answer=result.answer,
        citations=[Citation(**c.model_dump()) for c in result.citations],
        refused=result.refused,
        latency_ms=result.latency_ms,
        debug=result.debug if body.debug else None,
    )


@router.post("/stream", status_code=status.HTTP_200_OK)
async def query_stream(
    body: QueryRequest,
    request: Request,
    session: DbSession,
    tenant: CurrentTenantDep,
) -> EventSourceResponse:
    """SSE stream of {kind, data} events.

    Event kinds:
      - ``meta``     — query_id, retrieved citations (pre-generation)
      - ``token``    — incremental answer text
      - ``done``     — final {answer, citations, latency_ms, cost_usd}
      - ``error``    — {message, code}
    """
    cfg = _build_config(body)
    orch = RagOrchestrator(session=session, tenant_id=tenant.id, config=cfg)
    qid = uuid.uuid4()
    request_id = getattr(request.state, "request_id", None)

    async def event_gen():  # type: ignore[no-untyped-def]
        try:
            async for evt in orch.answer_stream(body.question, history=body.history, debug=body.debug):
                yield {"event": evt.kind, "data": json.dumps(evt.data)}
                if await request.is_disconnected():
                    return

            # Persist the final query record after stream closes.
            final = orch.last_result
            if final is not None:
                session.add(
                    Query(
                        id=qid,
                        tenant_id=tenant.id,
                        question=body.question,
                        rewritten=final.rewritten,
                        retrieved_ids=[str(c.chunk_id) for c in final.citations],
                        answer=final.answer,
                        citations={"items": [c.model_dump(mode="json") for c in final.citations]},
                        latency_ms=final.latency_ms,
                        cost_usd=final.cost_usd,
                        trace_id=request_id,
                        config_hash=cfg.hash(),
                    )
                )
                await session.commit()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.exception("query_stream.failed")
            yield {"event": "error", "data": json.dumps({"message": str(e), "code": "GENERATION_FAILED"})}

    return EventSourceResponse(event_gen())
