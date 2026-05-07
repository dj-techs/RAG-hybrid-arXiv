"""Unit tests for retrieval metrics."""

from __future__ import annotations

import math

from ragcore.eval.metrics import mrr, ndcg_at_k, precision_at_k, recall_at_k


def test_precision_at_k_basic() -> None:
    assert precision_at_k(["a", "b", "c"], ["a", "c"], k=2) == 0.5
    assert precision_at_k(["a", "b", "c"], ["a", "c"], k=3) == 2 / 3


def test_precision_handles_empty() -> None:
    assert precision_at_k([], ["a"], 5) == 0.0
    assert precision_at_k(["a"], [], 5) == 0.0


def test_recall_at_k() -> None:
    assert recall_at_k(["a", "b"], ["a", "b", "c"], k=2) == 2 / 3
    assert recall_at_k(["x", "y"], ["a"], k=2) == 0.0


def test_mrr_first_position() -> None:
    assert mrr(["a", "b"], ["a"]) == 1.0
    assert mrr(["x", "a", "b"], ["a"]) == 0.5
    assert mrr(["x", "y"], ["z"]) == 0.0


def test_ndcg_perfect_and_random() -> None:
    perfect = ndcg_at_k(["a", "b", "c"], ["a", "b", "c"], k=3)
    assert math.isclose(perfect, 1.0)
    none = ndcg_at_k(["x", "y"], ["a", "b"], k=2)
    assert none == 0.0
