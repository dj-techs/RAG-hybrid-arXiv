"""Retrieval metrics: P@k, R@k, MRR, nDCG@k.

Comparisons are by chunk_id (string); the eval harness provides ``expected_chunk_ids``
per question and the retrieved IDs from the orchestrator.
"""

from __future__ import annotations

import math
from collections.abc import Sequence


def precision_at_k(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> float:
    if k <= 0:
        return 0.0
    rel = set(relevant)
    if not rel:
        return 0.0
    top = retrieved[:k]
    if not top:
        return 0.0
    return sum(1 for r in top if r in rel) / float(k)


def recall_at_k(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> float:
    rel = set(relevant)
    if not rel:
        return 0.0
    top = retrieved[:k]
    return sum(1 for r in top if r in rel) / float(len(rel))


def mrr(retrieved: Sequence[str], relevant: Sequence[str], cutoff: int = 100) -> float:
    rel = set(relevant)
    if not rel:
        return 0.0
    for i, r in enumerate(retrieved[:cutoff], 1):
        if r in rel:
            return 1.0 / i
    return 0.0


def ndcg_at_k(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> float:
    """Binary-relevance nDCG@k. Sufficient for our use; weighted relevance not needed."""
    rel = set(relevant)
    if not rel:
        return 0.0
    dcg = 0.0
    for i, r in enumerate(retrieved[:k], 1):
        if r in rel:
            dcg += 1.0 / math.log2(i + 1)
    ideal_hits = min(len(rel), k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    return dcg / idcg if idcg else 0.0


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0
