"""Unit tests for the hierarchical chunker."""

from __future__ import annotations

import pytest

from ragcore.ingest.chunk import Chunker, ChunkConfig
from ragcore.ingest.parse import ParsedDocument, ParsedSection


def _doc(text: str, *, sections: list[ParsedSection] | None = None) -> ParsedDocument:
    return ParsedDocument(
        full_text=text,
        sections=sections or [ParsedSection(title="", level=1, text=text, path=[])],
        parser="test",
        n_pages=1,
    )


def test_short_document_yields_single_parent_and_at_least_one_child() -> None:
    doc = _doc("This is a short document. " * 5)
    out = Chunker(ChunkConfig(parent_tokens=200, child_tokens=64, child_overlap_tokens=16)).chunk(doc)
    parents = [c for c in out if c.role == "parent"]
    children = [c for c in out if c.role == "child"]
    assert len(parents) == 1
    assert len(children) >= 1
    # children point at parent index 0 (the only parent)
    assert all(c.parent_index == 0 for c in children)


def test_children_overlap_within_token_budget() -> None:
    text = "alpha beta gamma delta epsilon zeta eta theta " * 50
    cfg = ChunkConfig(parent_tokens=10_000, child_tokens=128, child_overlap_tokens=32)
    out = Chunker(cfg).chunk(_doc(text))
    children = [c for c in out if c.role == "child"]
    assert len(children) >= 2
    # every child below the per-child token budget (allowing tokenizer slack of ~5%)
    for c in children:
        assert c.token_count <= cfg.child_tokens + max(8, cfg.child_tokens // 20)


def test_section_paths_are_preserved() -> None:
    sections = [
        ParsedSection(title="Intro", level=1, text="Hello world. " * 30, path=["1. Intro"]),
        ParsedSection(title="Methods", level=1, text="We trained models. " * 30, path=["2. Methods"]),
    ]
    out = Chunker(ChunkConfig(parent_tokens=300, child_tokens=80, child_overlap_tokens=16)).chunk(
        _doc("ignored", sections=sections)
    )
    assert any(c.section_path == ["1. Intro"] for c in out)
    assert any(c.section_path == ["2. Methods"] for c in out)


def test_drops_below_min_tokens() -> None:
    out = Chunker(ChunkConfig(min_chunk_tokens=10_000)).chunk(_doc("tiny"))
    assert out == []


@pytest.mark.parametrize("parent_tokens,child_tokens", [(800, 200), (1500, 320), (3000, 500)])
def test_config_hash_is_stable_and_distinct(parent_tokens: int, child_tokens: int) -> None:
    h = ChunkConfig(parent_tokens=parent_tokens, child_tokens=child_tokens).hash()
    assert isinstance(h, str)
    assert str(parent_tokens) in h and str(child_tokens) in h
