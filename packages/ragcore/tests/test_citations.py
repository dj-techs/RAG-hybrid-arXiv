"""Unit tests for citation extraction + grounding."""

from __future__ import annotations

import uuid

from ragcore.generate.citations import extract_and_validate
from ragcore.retrieval.base import RetrievedChunk


def _ctx(n: int) -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            chunk_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            content=f"context-{i}",
            score=1.0,
            raw_score=1.0,
            rank=i,
            source="rerank",
            title=f"doc-{i}",
        )
        for i in range(1, n + 1)
    ]


def test_keeps_valid_citations_and_strips_invalid_ones() -> None:
    ctx = _ctx(3)
    answer = "Transformers are good [1]. Some other claim [4]. And another [2,3]."
    v = extract_and_validate(answer, ctx)
    assert sorted(v.cited_indices) == [1, 2, 3]
    assert "[4]" not in v.answer
    # invalid one stripped, valid pair preserved
    assert "[2,3]" in v.answer or "[2, 3]" in v.answer or "[1,2,3]" in v.answer or "[2,3]" in v.answer


def test_uncited_factual_sentence_marks_ungrounded() -> None:
    ctx = _ctx(2)
    answer = "Transformers are good [1]. They scale well to billions of parameters."
    v = extract_and_validate(answer, ctx)
    assert v.cited_indices == [1]
    assert v.grounded is False
    assert any("scale well" in s for s in v.uncited_sentences)


def test_no_citations_means_ungrounded() -> None:
    ctx = _ctx(2)
    v = extract_and_validate("This is just my opinion.", ctx)
    assert v.cited_indices == []
    assert v.grounded is False


def test_ignores_questions_in_grounding() -> None:
    ctx = _ctx(1)
    answer = "Transformers scale well [1]. What about RNNs?"
    v = extract_and_validate(answer, ctx)
    # Question shouldn't count as a missing-citation sentence.
    assert v.uncited_sentences == []
    assert v.grounded is True


def test_dedupe_indices() -> None:
    ctx = _ctx(2)
    answer = "Foo [1]. Bar [1]. Baz [2]."
    v = extract_and_validate(answer, ctx)
    assert v.cited_indices == [1, 2]
    assert len(v.used_citations) == 2
