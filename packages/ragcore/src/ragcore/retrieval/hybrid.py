"""Hybrid retrieval via Reciprocal Rank Fusion (RRF).

RRF is the canonical, score-free way to fuse heterogeneous rankers — proven
robust without needing learned weights. We optionally accept a per-source
weight multiplier for ablations.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass

from ragcore.retrieval.base import RetrievedChunk, Retriever
from ragcore.retrieval.bm25 import BM25Retriever
from ragcore.retrieval.dense import DenseRetriever


@dataclass(slots=True, frozen=True)
class RRFFuser:
    """Reciprocal-rank fusion with an additive smoothing constant ``k``.

    Score for chunk c = sum over retrievers r of  w_r / (k + rank_r(c))

    ``k`` defaults to 60 (the value used in the original RRF paper).
    """

    k: int = 60
    weights: dict[str, float] | None = None  # e.g. {"bm25": 1.0, "dense": 1.0}

    def fuse(self, results: list[list[RetrievedChunk]], *, top_k: int) -> list[RetrievedChunk]:
        # accumulate per-chunk
        accum: dict[uuid.UUID, RetrievedChunk] = {}
        scores: dict[uuid.UUID, float] = {}
        for ranked in results:
            for rc in ranked:
                w = (self.weights or {}).get(rc.source, 1.0)
                contrib = w / (self.k + rc.rank)
                scores[rc.chunk_id] = scores.get(rc.chunk_id, 0.0) + contrib
                # Keep the candidate object with the most populated metadata.
                accum.setdefault(rc.chunk_id, rc)

        ranked_ids = sorted(scores, key=lambda cid: scores[cid], reverse=True)[:top_k]
        out: list[RetrievedChunk] = []
        max_score = scores[ranked_ids[0]] if ranked_ids else 1.0
        for new_rank, cid in enumerate(ranked_ids, 1):
            base = accum[cid]
            out.append(
                RetrievedChunk(
                    chunk_id=base.chunk_id,
                    document_id=base.document_id,
                    content=base.content,
                    score=scores[cid] / max_score if max_score else 0.0,
                    raw_score=scores[cid],
                    rank=new_rank,
                    source="rrf",
                    title=base.title,
                    section_path=base.section_path,
                    parent_id=base.parent_id,
                    metadata={
                        "fused_from": list({rc.source for rc in _all_with_id(results, cid)}),
                    },
                )
            )
        return out


def _all_with_id(results: list[list[RetrievedChunk]], cid: uuid.UUID) -> list[RetrievedChunk]:
    out: list[RetrievedChunk] = []
    for ranked in results:
        for rc in ranked:
            if rc.chunk_id == cid:
                out.append(rc)
    return out


class HybridRetriever:
    """BM25 + dense, fused with RRF.

    A thin orchestrator: independent retrievers in parallel, fuse, return.
    Reranking is a *separate* stage applied on top by the orchestrator.
    """

    name = "hybrid"

    def __init__(
        self,
        *,
        bm25: BM25Retriever,
        dense: DenseRetriever,
        fuser: RRFFuser | None = None,
    ) -> None:
        self.bm25 = bm25
        self.dense = dense
        self.fuser = fuser or RRFFuser()

    async def retrieve(
        self,
        query: str,
        *,
        tenant_id: uuid.UUID,
        top_k: int,
        bm25_top_k: int | None = None,
        dense_top_k: int | None = None,
    ) -> tuple[list[RetrievedChunk], dict[str, list[RetrievedChunk]]]:
        bk = bm25_top_k or top_k
        dk = dense_top_k or top_k
        bm25_results, dense_results = await asyncio.gather(
            self.bm25.retrieve(query, tenant_id=tenant_id, top_k=bk),
            self.dense.retrieve(query, tenant_id=tenant_id, top_k=dk),
        )
        fused = self.fuser.fuse([bm25_results, dense_results], top_k=top_k)
        return fused, {"bm25": bm25_results, "dense": dense_results}
