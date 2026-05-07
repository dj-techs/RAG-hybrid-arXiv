"""BGE-M3 dense embedder via sentence-transformers.

Loaded lazily so that tests / lightweight CLIs don't pay the model load cost.
"""

from __future__ import annotations

import asyncio
from typing import Any

from ragcore.logging import get_logger

log = get_logger(__name__)


class BGEM3Embedder:
    """Local BGE-M3 dense embedder.

    BGE-M3 is multi-functional (dense + sparse + colbert); we use the dense head only
    because pgvector wants a single fixed-dim vector. Output is L2-normalized.
    """

    name = "bge-m3"
    dim = 1024

    def __init__(self, model_name: str = "BAAI/bge-m3", *, batch_size: int = 32, device: str | None = None):
        self.model_name = model_name
        self.batch_size = batch_size
        self.device = device
        self._model: Any = None
        self._lock = asyncio.Lock()

    async def _ensure_loaded(self) -> Any:
        if self._model is None:
            async with self._lock:
                if self._model is None:
                    log.info("bge_m3.loading", model=self.model_name, device=self.device or "auto")
                    # Heavy import — keep inside method.
                    from sentence_transformers import SentenceTransformer

                    self._model = await asyncio.to_thread(
                        SentenceTransformer, self.model_name, device=self.device
                    )
                    log.info("bge_m3.loaded")
        return self._model

    async def _encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = await self._ensure_loaded()
        # ``encode`` is CPU/GPU-blocking; use thread.
        vectors = await asyncio.to_thread(
            model.encode,
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return [v.tolist() for v in vectors]

    async def embed_passages(self, texts: list[str]) -> list[list[float]]:
        # BGE-M3 doesn't require a prefix for passages.
        return await self._encode(texts)

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        # BGE-M3 query prefix improves retrieval for short queries.
        return await self._encode([f"Represent this query for retrieval: {t}" for t in texts])
