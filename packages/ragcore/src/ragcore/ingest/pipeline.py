"""End-to-end ingestion pipeline.

Idempotent on ``(tenant_id, content_hash)``. Resumable: a partially-ingested
document is detected by re-running, which short-circuits at the first index.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ragcore.db.models import Chunk, Document, Tenant
from ragcore.db.session import get_session_factory
from ragcore.embed import build_embedder
from ragcore.embed.base import EmbeddingProvider
from ragcore.ingest.chunk import Chunker, ChunkConfig, ChunkSpec
from ragcore.ingest.fetch import ArxivFetcher, FetchedDocument
from ragcore.ingest.parse import parse_pdf
from ragcore.logging import get_logger

log = get_logger(__name__)


@dataclass(slots=True)
class IngestStats:
    fetched: int = 0
    skipped_existing: int = 0
    parsed: int = 0
    chunked: int = 0
    embedded: int = 0
    inserted: int = 0
    failed: int = 0


class IngestPipeline:
    """Composable end-to-end pipeline. Use ``run_arxiv_ingest`` from the CLI."""

    def __init__(
        self,
        *,
        tenant_id: uuid.UUID,
        chunker: Chunker | None = None,
        embedder: EmbeddingProvider | None = None,
        embed_batch: int = 64,
    ) -> None:
        self.tenant_id = tenant_id
        self.chunker = chunker or Chunker(ChunkConfig())
        self.embedder = embedder or build_embedder()
        self.embed_batch = embed_batch

    async def run_arxiv(
        self, *, query: str, max_results: int, on_progress=None
    ) -> IngestStats:
        stats = IngestStats()
        fetcher = ArxivFetcher()
        factory = get_session_factory()

        async for fetched in fetcher.search(query=query, max_results=max_results):
            stats.fetched += 1
            try:
                async with factory() as session:
                    inserted = await self._ingest_one(session, fetched)
                    if inserted is None:
                        stats.skipped_existing += 1
                    else:
                        stats.parsed += 1
                        stats.chunked += inserted["chunks"]
                        stats.embedded += inserted["embedded"]
                        stats.inserted += 1
                    await session.commit()
            except Exception as e:
                stats.failed += 1
                log.exception("ingest.failed", arxiv_id=fetched.arxiv_id, error=str(e))
            if on_progress is not None:
                await on_progress(stats)
        return stats

    async def _ingest_one(
        self, session: AsyncSession, fetched: FetchedDocument
    ) -> dict[str, int] | None:
        # Idempotency: dedupe by (tenant, content_hash).
        existing = (
            await session.execute(
                select(Document.id).where(
                    Document.tenant_id == self.tenant_id,
                    Document.content_hash == fetched.content_hash,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return None

        # Parse → chunk
        log.info("ingest.parsing", arxiv_id=fetched.arxiv_id, bytes=len(fetched.pdf_bytes))
        parsed = await asyncio.to_thread(parse_pdf, fetched.pdf_bytes)
        specs = self.chunker.chunk(parsed)
        if not specs:
            log.warning("ingest.no_chunks", arxiv_id=fetched.arxiv_id)
            return None

        # Insert document.
        doc_id = uuid.uuid4()
        session.add(
            Document(
                id=doc_id,
                tenant_id=self.tenant_id,
                source_uri=fetched.source_uri,
                title=fetched.title,
                authors=fetched.authors,
                published_at=fetched.published,
                content_hash=fetched.content_hash,
                metadata_={
                    "arxiv_id": fetched.arxiv_id,
                    "abstract": fetched.abstract,
                    "pdf_uri": fetched.pdf_uri,
                    "n_pages": parsed.n_pages,
                    "parser": parsed.parser,
                },
            )
        )
        await session.flush()

        # Allocate IDs for parents first so children can reference them.
        parent_ids: dict[int, uuid.UUID] = {}
        chunk_rows: list[dict[str, object]] = []
        child_specs: list[tuple[int, ChunkSpec]] = []

        for spec in specs:
            cid = uuid.uuid4()
            if spec.role == "parent":
                parent_ids[spec.chunk_index] = cid
            chunk_rows.append(
                {
                    "id": cid,
                    "document_id": doc_id,
                    "tenant_id": self.tenant_id,
                    "parent_id": None,  # filled below for children
                    "chunk_index": spec.chunk_index,
                    "content": spec.content,
                    "token_count": spec.token_count,
                    "section_path": spec.section_path,
                    "embedding": None,
                    "metadata": {"role": spec.role},
                }
            )
            if spec.role == "child" and spec.parent_index is not None:
                child_specs.append((len(chunk_rows) - 1, spec))

        # Hook up child → parent IDs.
        for idx, spec in child_specs:
            assert spec.parent_index is not None
            parent_uuid = parent_ids.get(_parent_chunk_index_in_specs(specs, spec.parent_index))
            chunk_rows[idx]["parent_id"] = parent_uuid

        # Embed (children only; parents are for context expansion, not retrieval).
        children_idxs = [
            i for i, (row, spec) in enumerate(zip(chunk_rows, specs)) if spec.role == "child"
        ]
        embedded = 0
        for batch_start in range(0, len(children_idxs), self.embed_batch):
            batch = children_idxs[batch_start : batch_start + self.embed_batch]
            texts = [chunk_rows[i]["content"] for i in batch]
            vectors = await self.embedder.embed_passages(texts)  # type: ignore[arg-type]
            for i, vec in zip(batch, vectors):
                chunk_rows[i]["embedding"] = vec
                embedded += 1

        # Bulk insert.
        await session.execute(pg_insert(Chunk).values(chunk_rows))
        log.info(
            "ingest.inserted",
            arxiv_id=fetched.arxiv_id,
            chunks=len(chunk_rows),
            embedded=embedded,
        )
        return {"chunks": len(chunk_rows), "embedded": embedded}


def _parent_chunk_index_in_specs(specs: list[ChunkSpec], parent_index: int) -> int:
    """Map a 'parent_index' in the parents list to its chunk_index in the flat ``specs``."""
    seen = -1
    for s in specs:
        if s.role == "parent":
            seen += 1
            if seen == parent_index:
                return s.chunk_index
    raise ValueError(f"parent_index {parent_index} not found in specs")


async def _ensure_tenant(session: AsyncSession, name: str) -> uuid.UUID:
    row = (await session.execute(select(Tenant).where(Tenant.name == name))).scalar_one_or_none()
    if row is None:
        row = Tenant(id=uuid.uuid4(), name=name)
        session.add(row)
        await session.flush()
    return row.id


async def run_arxiv_ingest(
    *, query: str, max_results: int, tenant_name: str = "default"
) -> IngestStats:
    """CLI entrypoint."""
    factory = get_session_factory()
    async with factory() as session:
        tenant_id = await _ensure_tenant(session, tenant_name)
        await session.commit()

    pipeline = IngestPipeline(tenant_id=tenant_id)

    async def _log_progress(stats: IngestStats) -> None:
        log.info(
            "ingest.progress",
            fetched=stats.fetched,
            inserted=stats.inserted,
            skipped=stats.skipped_existing,
            failed=stats.failed,
        )

    stats = await pipeline.run_arxiv(query=query, max_results=max_results, on_progress=_log_progress)
    log.info("ingest.done", **stats.__dict__)
    return stats
