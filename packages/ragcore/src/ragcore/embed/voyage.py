"""Voyage AI embedder — used for tuning experiments comparing against BGE-M3."""

from __future__ import annotations

import asyncio
from typing import Any

from ragcore.logging import get_logger
from ragcore.settings import get_settings

log = get_logger(__name__)


class VoyageEmbedder:
    name = "voyage"

    def __init__(self, model: str = "voyage-3-large", *, dim: int = 1024):
        self.model = model
        self.dim = dim
        self._client: Any = None

    async def _client_(self) -> Any:
        if self._client is None:
            import voyageai

            key = get_settings().voyage_api_key
            self._client = voyageai.AsyncClient(api_key=key.get_secret_value() if key else None)
        return self._client

    async def _embed(self, texts: list[str], *, input_type: str) -> list[list[float]]:
        if not texts:
            return []
        client = await self._client_()
        result = await client.embed(texts, model=self.model, input_type=input_type)
        return list(result.embeddings)

    async def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return await self._embed(texts, input_type="document")

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return await self._embed(texts, input_type="query")
