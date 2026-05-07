"""Unit tests for RRF fusion."""

from __future__ import annotations

import uuid

from ragcore.retrieval.base import RetrievedChunk
from ragcore.retrieval.hybrid import RRFFuser


def _chunk(rank: int, source: str, *, cid: uuid.UUID | None = None) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=cid or uuid.uuid4(),
        document_id=uuid.uuid4(),
        content=f"chunk-{rank}",
        score=1.0 / rank,
        raw_score=1.0 / rank,
        rank=rank,
        source=source,
    )


def test_rrf_combines_two_rankers_and_orders_by_summed_reciprocal_rank() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    bm25 = [_chunk(1, "bm25", cid=a), _chunk(2, "bm25", cid=b), _chunk(3, "bm25", cid=c)]
    dense = [_chunk(1, "dense", cid=b), _chunk(2, "dense", cid=a), _chunk(3, "dense", cid=c)]

    fused = RRFFuser(k=60).fuse([bm25, dense], top_k=3)
    # b: 1/61 + 1/61, a: 1/61 + 1/62 ⇒ b first then a then c.
    assert [r.chunk_id for r in fused] == [b, a, c]
    assert all(r.source == "rrf" for r in fused)


def test_rrf_handles_empty_inputs() -> None:
    fused = RRFFuser().fuse([[], []], top_k=10)
    assert fused == []


def test_rrf_weights_shift_ranking() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    bm25 = [_chunk(1, "bm25", cid=a)]
    dense = [_chunk(1, "dense", cid=b)]
    biased = RRFFuser(weights={"bm25": 5.0, "dense": 1.0}).fuse([bm25, dense], top_k=2)
    assert biased[0].chunk_id == a


def test_rrf_records_fused_from_metadata() -> None:
    a = uuid.uuid4()
    bm25 = [_chunk(1, "bm25", cid=a)]
    dense = [_chunk(1, "dense", cid=a)]
    [r] = RRFFuser().fuse([bm25, dense], top_k=1)
    assert set(r.metadata["fused_from"]) == {"bm25", "dense"}
