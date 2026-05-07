"""BM25-style lexical retriever via Postgres ``tsvector`` + ``ts_rank_cd``.

We deliberately do *not* depend on ParadeDB / pg_search. ``ts_rank_cd`` is a
length-normalized cover-density rank that approximates BM25 well enough for the
hybrid stage; the cross-encoder reranker absorbs any remaining gap.

Robust against query syntax errors via ``websearch_to_tsquery``.
"""

from __future__ import annotations

import uuid

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from ragcore.retrieval.base import RetrievedChunk

# Children only (parents are not embedded; we don't want them in BM25 either to keep
# the candidate sets aligned across retrievers — we'll expand to parents post-rerank).
_SQL = text(
    """
    WITH q AS (
      SELECT websearch_to_tsquery('english', :query) AS tsq
    )
    SELECT
        c.id,
        c.document_id,
        c.content,
        c.section_path,
        c.parent_id,
        d.title,
        ts_rank_cd(c.content_tsv, q.tsq) AS raw_score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    , q
    WHERE c.tenant_id = :tenant_id
      AND (c.metadata->>'role') = 'child'
      AND c.content_tsv @@ q.tsq
    ORDER BY raw_score DESC
    LIMIT :top_k
    """
)


def _normalize_scores(rows: list[tuple]) -> list[float]:
    if not rows:
        return []
    raws = [float(r[-1]) for r in rows]
    mx = max(raws) or 1.0
    return [r / mx for r in raws]


class BM25Retriever:
    name = "bm25"

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def retrieve(
        self, query: str, *, tenant_id: uuid.UUID, top_k: int
    ) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        result = await self.session.execute(
            _SQL.bindparams(
                bindparam("query", value=query),
                bindparam("tenant_id", value=tenant_id),
                bindparam("top_k", value=top_k),
            )
        )
        rows = result.all()
        norms = _normalize_scores(rows)
        out: list[RetrievedChunk] = []
        for rank, (cid, doc_id, content, section_path, parent_id, title, raw_score) in enumerate(rows, 1):
            out.append(
                RetrievedChunk(
                    chunk_id=cid,
                    document_id=doc_id,
                    content=content,
                    score=norms[rank - 1],
                    raw_score=float(raw_score),
                    rank=rank,
                    source=self.name,
                    title=title,
                    section_path=list(section_path or []),
                    parent_id=parent_id,
                )
            )
        return out
