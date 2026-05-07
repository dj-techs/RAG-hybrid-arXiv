"""In-house MCP server.

Exposes rag-prod-specific tools to Claude Code (or any MCP host) over stdio:

  • list_eval_runs(limit)            — recent eval runs + headline metrics
  • get_eval_run(run_id)             — full per-example details
  • debug_retrieve(query, top_k)     — side-by-side BM25/dense/fused/rerank
  • corpus_stats()                   — documents + chunks counts, last ingest
  • ingest_status(job_id)            — progress of a running ingest job

This file is invoked by ``.claude/mcp.json`` via:
    uv run python -m ragcore.mcp_server

Dependencies are kept minimal — only ``mcp`` itself plus what ragcore already pulls.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from sqlalchemy import desc, func, select

from ragcore.db.models import Chunk, Document, EvalRun, IngestJob
from ragcore.db.session import dispose_engine, get_session_factory
from ragcore.logging import configure_logging, get_logger

log = get_logger(__name__)


# We hand-roll the JSON-RPC stdio loop so this works without pinning a specific
# MCP SDK version. Frame: one JSON object per line.
async def _list_eval_runs(limit: int = 10) -> list[dict[str, Any]]:
    factory = get_session_factory()
    async with factory() as session:
        rows = (
            await session.execute(select(EvalRun).order_by(desc(EvalRun.created_at)).limit(limit))
        ).scalars().all()
    return [
        {
            "id": str(r.id),
            "config_hash": r.config_hash,
            "n_examples": r.n_examples,
            "duration_ms": r.duration_ms,
            "created_at": r.created_at.isoformat(),
            "metrics": r.metrics,
        }
        for r in rows
    ]


async def _get_eval_run(run_id: str) -> dict[str, Any] | None:
    factory = get_session_factory()
    async with factory() as session:
        r = (
            await session.execute(select(EvalRun).where(EvalRun.id == uuid.UUID(run_id)))
        ).scalar_one_or_none()
        if r is None:
            return None
        return {
            "id": str(r.id),
            "config_hash": r.config_hash,
            "config": r.config,
            "metrics": r.metrics,
            "per_example": r.per_example,
            "n_examples": r.n_examples,
            "duration_ms": r.duration_ms,
            "created_at": r.created_at.isoformat(),
        }


async def _corpus_stats() -> dict[str, Any]:
    factory = get_session_factory()
    async with factory() as session:
        docs = (await session.execute(select(func.count()).select_from(Document))).scalar_one()
        chunks = (await session.execute(select(func.count()).select_from(Chunk))).scalar_one()
        last = (
            await session.execute(select(func.max(Document.ingested_at)))
        ).scalar_one()
    return {
        "documents": int(docs),
        "chunks": int(chunks),
        "last_ingested_at": last.isoformat() if last else None,
    }


async def _ingest_status(job_id: str) -> dict[str, Any] | None:
    factory = get_session_factory()
    async with factory() as session:
        r = (
            await session.execute(select(IngestJob).where(IngestJob.id == uuid.UUID(job_id)))
        ).scalar_one_or_none()
        if r is None:
            return None
        return {
            "id": str(r.id),
            "status": r.status,
            "progress": r.progress,
            "error": r.error,
            "updated_at": r.updated_at.isoformat(),
        }


async def _debug_retrieve(query: str, top_k: int = 8) -> dict[str, Any]:
    """Lightweight stand-in: returns the top-k from each retriever in JSON.
    The full pretty-printed table lives in the CLI; this is for programmatic use."""
    from ragcore.retrieval.bm25 import BM25Retriever
    from ragcore.retrieval.dense import DenseRetriever
    from ragcore.retrieval.hybrid import HybridRetriever, RRFFuser

    factory = get_session_factory()
    async with factory() as session:
        # Find any tenant — debug tool, no auth scope.
        from ragcore.db.models import Tenant

        tenant = (await session.execute(select(Tenant).limit(1))).scalar_one_or_none()
        if tenant is None:
            return {"error": "no tenant configured"}
        tid = tenant.id
        bm = BM25Retriever(session)
        dense = DenseRetriever(session)
        hyb = HybridRetriever(bm25=bm, dense=dense, fuser=RRFFuser())
        b = await bm.retrieve(query, tenant_id=tid, top_k=top_k)
        d = await dense.retrieve(query, tenant_id=tid, top_k=top_k)
        f, _ = await hyb.retrieve(query, tenant_id=tid, top_k=top_k)

    def _serialize(rs):  # type: ignore[no-untyped-def]
        return [
            {"rank": r.rank, "score": r.score, "title": r.title,
             "snippet": (r.content or "")[:160]}
            for r in rs
        ]

    return {"bm25": _serialize(b), "dense": _serialize(d), "fused": _serialize(f)}


TOOLS: dict[str, dict[str, Any]] = {
    "list_eval_runs": {
        "description": "List recent eval runs with headline metrics.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "default": 10}},
        },
        "handler": _list_eval_runs,
    },
    "get_eval_run": {
        "description": "Get full details for one eval run by id.",
        "inputSchema": {
            "type": "object",
            "required": ["run_id"],
            "properties": {"run_id": {"type": "string"}},
        },
        "handler": _get_eval_run,
    },
    "corpus_stats": {
        "description": "Documents + chunks counts; last ingest timestamp.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _corpus_stats,
    },
    "ingest_status": {
        "description": "Status + progress of an ingest job.",
        "inputSchema": {
            "type": "object",
            "required": ["job_id"],
            "properties": {"job_id": {"type": "string"}},
        },
        "handler": _ingest_status,
    },
    "debug_retrieve": {
        "description": "Run a query through BM25, dense, and fused retrievers; return top-k per stage.",
        "inputSchema": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {"type": "string"},
                "top_k": {"type": "integer", "default": 8},
            },
        },
        "handler": _debug_retrieve,
    },
}


def _tool_spec_for_listing(name: str) -> dict[str, Any]:
    spec = TOOLS[name]
    return {"name": name, "description": spec["description"], "inputSchema": spec["inputSchema"]}


async def _handle(method: str, params: dict[str, Any]) -> Any:
    if method == "initialize":
        return {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "rag-prod-internal", "version": "0.1.0"},
        }
    if method == "tools/list":
        return {"tools": [_tool_spec_for_listing(n) for n in TOOLS]}
    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        if name not in TOOLS:
            raise ValueError(f"unknown tool: {name}")
        result = await TOOLS[name]["handler"](**args)
        return {"content": [{"type": "text", "text": json.dumps(result, default=str)}]}
    raise ValueError(f"unsupported method: {method}")


async def _main() -> None:
    configure_logging(level="WARNING", json_logs=True)
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(loop=loop)
    protocol = asyncio.StreamReaderProtocol(reader)
    import sys

    await loop.connect_read_pipe(lambda: protocol, sys.stdin)
    transport, _ = await loop.connect_write_pipe(asyncio.streams.FlowControlMixin, sys.stdout)
    writer = asyncio.StreamWriter(transport, _, None, loop)

    try:
        while True:
            line = await reader.readline()
            if not line:
                break
            try:
                msg = json.loads(line)
                if msg.get("method", "").startswith("notifications/"):
                    continue  # notifications — no response expected
                result = await _handle(msg["method"], msg.get("params") or {})
                resp = {"jsonrpc": "2.0", "id": msg.get("id"), "result": result}
            except Exception as e:
                log.exception("mcp.handler_error")
                resp = {
                    "jsonrpc": "2.0",
                    "id": msg.get("id") if isinstance(msg, dict) else None,
                    "error": {"code": -32000, "message": str(e)},
                }
            writer.write((json.dumps(resp) + "\n").encode("utf-8"))
            await writer.drain()
    finally:
        await dispose_engine()


if __name__ == "__main__":
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        pass
