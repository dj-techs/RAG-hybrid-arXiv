"""Hierarchical chunking.

Each document yields:
  • parent chunks (~1500 tokens, section-aligned) for context expansion at retrieval time
  • child chunks (~300 tokens, ~50 token overlap) — these are what we embed and retrieve

Both are persisted; ``Chunk.parent_id`` links a child to its parent.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

import tiktoken

from ragcore.ingest.parse import ParsedDocument, ParsedSection
from ragcore.logging import get_logger

log = get_logger(__name__)

# Use cl100k_base — close enough for sizing across BGE/Claude/OpenAI tokenizers.
_ENC = tiktoken.get_encoding("cl100k_base")


@dataclass(slots=True, frozen=True)
class ChunkConfig:
    parent_tokens: int = 1500
    child_tokens: int = 320
    child_overlap_tokens: int = 64
    min_chunk_tokens: int = 32  # drop below this

    def hash(self) -> str:
        return f"p{self.parent_tokens}-c{self.child_tokens}-o{self.child_overlap_tokens}"


@dataclass(slots=True)
class ChunkSpec:
    """A chunk ready to be persisted."""

    role: Literal["parent", "child"]
    chunk_index: int
    content: str
    token_count: int
    section_path: list[str]
    parent_index: int | None = None  # set on children — points at parent ``chunk_index``


def _tokens(s: str) -> list[int]:
    return _ENC.encode(s, disallowed_special=())


def _detok(toks: list[int]) -> str:
    return _ENC.decode(toks)


def _split_with_overlap(
    text: str, *, target: int, overlap: int
) -> Iterator[tuple[str, int]]:
    """Token-based sliding window. Yields ``(text, token_count)``."""
    toks = _tokens(text)
    if not toks:
        return
    if len(toks) <= target:
        yield text, len(toks)
        return
    step = max(1, target - overlap)
    for start in range(0, len(toks), step):
        window = toks[start : start + target]
        if not window:
            break
        yield _detok(window), len(window)
        if start + target >= len(toks):
            break


def _section_to_parents(section: ParsedSection, cfg: ChunkConfig) -> list[ChunkSpec]:
    """Carve a section into parent-sized chunks."""
    out: list[ChunkSpec] = []
    text = section.text.strip()
    if not text:
        return out
    for piece, n in _split_with_overlap(text, target=cfg.parent_tokens, overlap=0):
        if n < cfg.min_chunk_tokens:
            continue
        out.append(
            ChunkSpec(
                role="parent",
                chunk_index=-1,  # set by caller after concat
                content=piece,
                token_count=n,
                section_path=section.path,
            )
        )
    return out


class Chunker:
    """Stateless chunker. ``chunk(parsed)`` returns a flat ordered list of specs."""

    def __init__(self, config: ChunkConfig | None = None) -> None:
        self.config = config or ChunkConfig()

    def chunk(self, parsed: ParsedDocument) -> list[ChunkSpec]:
        cfg = self.config
        # 1) parents from sections
        parents: list[ChunkSpec] = []
        for sec in parsed.sections or [
            ParsedSection(title="", level=1, text=parsed.full_text, path=[])
        ]:
            parents.extend(_section_to_parents(sec, cfg))

        if not parents:
            log.warning("chunk.empty_document")
            return []

        # 2) children from each parent
        ordered: list[ChunkSpec] = []
        for p_idx, parent in enumerate(parents):
            parent.__dict__["chunk_index"] = len(ordered)
            ordered.append(parent)
            for piece, n in _split_with_overlap(
                parent.content, target=cfg.child_tokens, overlap=cfg.child_overlap_tokens
            ):
                if n < cfg.min_chunk_tokens:
                    continue
                ordered.append(
                    ChunkSpec(
                        role="child",
                        chunk_index=len(ordered),
                        content=piece,
                        token_count=n,
                        section_path=parent.section_path,
                        parent_index=p_idx,
                    )
                )
        return ordered
