"""Retriever protocol + the canonical ``RetrievedChunk`` value object."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(slots=True)
class RetrievedChunk:
    """One retrieved candidate, normalized across retrievers."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    content: str
    score: float                          # the retriever's normalized score (0..1)
    raw_score: float                      # the retriever's native score
    rank: int                             # 1-indexed rank within this retriever
    source: str                           # "bm25" | "dense" | "rrf" | "rerank"
    title: str | None = None
    section_path: list[str] = field(default_factory=list)
    parent_id: uuid.UUID | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def model_dump(self) -> dict[str, Any]:
        return {
            "chunk_id": str(self.chunk_id),
            "document_id": str(self.document_id),
            "content": self.content,
            "score": self.score,
            "raw_score": self.raw_score,
            "rank": self.rank,
            "source": self.source,
            "title": self.title,
            "section_path": self.section_path,
            "parent_id": str(self.parent_id) if self.parent_id else None,
            "metadata": self.metadata,
        }


class Retriever(Protocol):
    name: str

    async def retrieve(self, query: str, *, tenant_id: uuid.UUID, top_k: int) -> list[RetrievedChunk]:
        ...
