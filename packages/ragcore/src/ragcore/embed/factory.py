"""Embedder factory + registry. Picks an implementation by name."""

from __future__ import annotations

from ragcore.embed.base import EmbeddingProvider
from ragcore.embed.bge_m3 import BGEM3Embedder
from ragcore.embed.voyage import VoyageEmbedder
from ragcore.settings import get_settings

# Singleton cache so model load happens once per process.
_cache: dict[str, EmbeddingProvider] = {}


def build_embedder(name: str | None = None) -> EmbeddingProvider:
    """Build (or fetch from cache) an embedder by name.

    Names: ``bge-m3`` (default), ``voyage``, or any model id starting with ``BAAI/``
    (treated as bge-m3 with a different model_name).
    """
    if name is None:
        name = get_settings().embedding_model

    if name in _cache:
        return _cache[name]

    if name in {"bge-m3", "BAAI/bge-m3"}:
        emb = BGEM3Embedder(model_name="BAAI/bge-m3")
    elif name.startswith("BAAI/"):
        emb = BGEM3Embedder(model_name=name)
    elif name == "voyage" or name.startswith("voyage-"):
        emb = VoyageEmbedder(model=name if name.startswith("voyage-") else "voyage-3-large")
    else:
        raise ValueError(f"unknown embedder: {name}")

    _cache[name] = emb
    return emb
