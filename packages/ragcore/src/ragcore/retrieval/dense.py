"""Dense retrieval via pgvector HNSW + cosine distance.

Uses the embedder configured in settings to encode the query.
"""

from __future__ import annotations

import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from ragcore.embed import build_embedder
from ragcore.embed.base import EmbeddingProvider
from ragcore.retrieval.base import RetrievedChunk
from ragcore.settings import get_settings

# 1 - cosine_distance gives cosine similarity in [-1, 1]; for normalized vectors
# it falls in [0, 1] which we then leave as-is for the score.
_SQL = text(
    """
    SELECT
        c.id,
        c.document_id,
        c.content,
        c.section_path,
        c.parent_id,
        d.title,
        1 - (c.embedding <=> :qvec) AS raw_score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE c.tenant_id = :tenant_id
      AND c.embedding IS NOT NULL
    ORDER BY c.embedding <=> :qvec
    LIMIT :top_k
    """
).bindparams(bindparam("qvec", type_=Vector(1024)))


class DenseRetriever:
    name = "dense"

    def __init__(self, session: AsyncSession, embedder: EmbeddingProvider | None = None) -> None:
        self.session = session
        self.embedder = embedder or build_embedder()
        self._dim = get_settings().embedding_dim

    async def retrieve(
        self, query: str, *, tenant_id: uuid.UUID, top_k: int
    ) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        vectors = await self.embedder.embed_queries([query])
        qvec = vectors[0]
        if len(qvec) != self._dim:  # configuration sanity check
            raise ValueError(
                f"embedding dim mismatch: got {len(qvec)} but settings.embedding_dim={self._dim}"
            )

        # ef_search tuning per-request: tune for recall vs latency.
        await self.session.execute(text("SET LOCAL hnsw.ef_search = :ef").bindparams(ef=max(40, top_k * 2)))

        result = await self.session.execute(
            _SQL.bindparams(qvec=qvec, tenant_id=tenant_id, top_k=top_k)
        )
        rows = result.all()
        out: list[RetrievedChunk] = []
        for rank, (cid, doc_id, content, section_path, parent_id, title, raw_score) in enumerate(rows, 1):
            similarity = float(raw_score)
            # Already in [0,1] for normalized embeddings; clamp defensively.
            similarity = max(0.0, min(1.0, similarity))
            out.append(
                RetrievedChunk(
                    chunk_id=cid,
                    document_id=doc_id,
                    content=content,
                    score=similarity,
                    raw_score=similarity,
                    rank=rank,
                    source=self.name,
                    title=title,
                    section_path=list(section_path or []),
                    parent_id=parent_id,
                )
            )
        return out
