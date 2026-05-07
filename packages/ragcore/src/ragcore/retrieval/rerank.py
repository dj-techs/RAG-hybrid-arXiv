"""Cross-encoder reranking via ``BAAI/bge-reranker-v2-m3``.

Loaded lazily; runs on CPU by default (acceptable at top-50). GPU autodetected.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from ragcore.logging import get_logger
from ragcore.retrieval.base import RetrievedChunk
from ragcore.settings import get_settings

log = get_logger(__name__)


class CrossEncoderReranker:
    name = "rerank"

    def __init__(self, model_name: str | None = None, *, device: str | None = None) -> None:
        self.model_name = model_name or get_settings().reranker_model
        self.device = device
        self._model: Any = None
        self._lock = asyncio.Lock()

    async def _ensure(self) -> Any:
        if self._model is None:
            async with self._lock:
                if self._model is None:
                    from sentence_transformers import CrossEncoder

                    log.info("rerank.loading", model=self.model_name)
                    self._model = await asyncio.to_thread(CrossEncoder, self.model_name, device=self.device)
                    log.info("rerank.loaded")
        return self._model

    async def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        *,
        top_k: int,
        min_score: float = 0.0,
    ) -> list[RetrievedChunk]:
        if not candidates:
            return []
        model = await self._ensure()
        pairs = [(query, c.content) for c in candidates]
        raw = await asyncio.to_thread(model.predict, pairs, show_progress_bar=False)
        # Normalize via sigmoid-ish so we have a stable [0,1] score for the refusal threshold.
        scored = [(float(s), c) for s, c in zip(raw, candidates)]
        scored.sort(key=lambda t: t[0], reverse=True)

        kept: list[RetrievedChunk] = []
        max_s = scored[0][0] if scored else 0.0
        scale = max(1.0, abs(max_s)) if max_s != 0 else 1.0
        for new_rank, (s, c) in enumerate(scored[:top_k], 1):
            if s < min_score:
                continue
            kept.append(
                RetrievedChunk(
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    content=c.content,
                    score=max(0.0, min(1.0, (s + scale) / (2 * scale))),
                    raw_score=s,
                    rank=new_rank,
                    source=self.name,
                    title=c.title,
                    section_path=c.section_path,
                    parent_id=c.parent_id,
                    metadata={**c.metadata, "pre_rerank_source": c.source, "pre_rerank_rank": c.rank},
                )
            )
        return kept


def parent_expand(
    candidates: list[RetrievedChunk],
    parent_lookup: dict[uuid.UUID, str],
) -> list[RetrievedChunk]:
    """Replace child content with its parent's content for context expansion at generation time.

    Children remain the *retrieval* unit (precision); parents provide the *context* unit (recall).
    """
    out: list[RetrievedChunk] = []
    for c in candidates:
        if c.parent_id and c.parent_id in parent_lookup:
            out.append(
                RetrievedChunk(
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    content=parent_lookup[c.parent_id],
                    score=c.score,
                    raw_score=c.raw_score,
                    rank=c.rank,
                    source=c.source,
                    title=c.title,
                    section_path=c.section_path,
                    parent_id=c.parent_id,
                    metadata={**c.metadata, "expanded": True, "child_content": c.content},
                )
            )
        else:
            out.append(c)
    return out
