"""Common embedding-provider interface."""

from __future__ import annotations

from typing import Protocol


class EmbeddingProvider(Protocol):
    """An async-capable embedding provider.

    All implementations must:
      • produce L2-normalized vectors of length ``dim``
      • support distinct prompts for ``passage`` (corpus) and ``query`` (search)
        even if the underlying model treats them identically
      • be safe to call concurrently
    """

    name: str
    dim: int

    async def embed_passages(self, texts: list[str]) -> list[list[float]]:
        ...

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        ...
