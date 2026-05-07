"""Centralized settings via pydantic-settings.

All env vars are read here. No other module reads ``os.environ`` directly.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Environment ──────────────────────────────────────────────────────
    api_env: Literal["dev", "staging", "prod", "test"] = "dev"
    api_log_level: str = "INFO"

    # ── Required secrets ─────────────────────────────────────────────────
    anthropic_api_key: SecretStr

    # ── Database ─────────────────────────────────────────────────────────
    database_url: str = "postgresql+asyncpg://rag:ragpass@localhost:5432/ragprod"

    # ── Redis ────────────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"

    # ── API ──────────────────────────────────────────────────────────────
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # ── Models ───────────────────────────────────────────────────────────
    llm_model_generation: str = "claude-sonnet-4-6"
    llm_model_fast: str = "claude-haiku-4-5-20251001"
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 1024
    reranker_model: str = "BAAI/bge-reranker-v2-m3"

    # ── Retrieval defaults ───────────────────────────────────────────────
    retrieval_bm25_top_k: int = 60
    retrieval_dense_top_k: int = 60
    retrieval_fusion_k: int = 60
    retrieval_rerank_top_k: int = 20
    retrieval_final_top_k: int = 8
    retrieval_min_rerank_score: float = 0.05

    # ── Optional providers ───────────────────────────────────────────────
    voyage_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    cohere_api_key: SecretStr | None = None

    # ── Observability ────────────────────────────────────────────────────
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str | None = None
    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "rag-prod-api"

    # ── Frontend (passed through) ────────────────────────────────────────
    next_public_api_url: str = "http://localhost:8000"

    @property
    def is_prod(self) -> bool:
        return self.api_env == "prod"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings accessor. Override via ``get_settings.cache_clear()`` in tests."""
    return Settings()  # type: ignore[call-arg]
