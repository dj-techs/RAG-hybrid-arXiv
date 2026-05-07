"""End-to-end RAG orchestrator.

Stages (each independently disable-able for ablations):
  1. Query understanding   — Haiku rewrite + optional HyDE
  2. Retrieval             — BM25 + dense in parallel
  3. Fusion                — RRF
  4. Reranking             — cross-encoder (bge-reranker-v2-m3)
  5. Parent-doc expansion  — replace child with its parent for context
  6. Generation            — Sonnet streaming with citation enforcement
  7. Validation            — citation extraction; refusal if ungrounded
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from anthropic import AsyncAnthropic
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ragcore.db.models import Chunk
from ragcore.generate.citations import ValidatedAnswer, extract_and_validate
from ragcore.generate.prompts import (
    GENERATION_SYSTEM,
    PROMPT_VERSION,
    render_context_block,
    render_user_message,
)
from ragcore.logging import get_logger
from ragcore.retrieval.base import RetrievedChunk
from ragcore.retrieval.bm25 import BM25Retriever
from ragcore.retrieval.dense import DenseRetriever
from ragcore.retrieval.hybrid import HybridRetriever, RRFFuser
from ragcore.retrieval.query_rewrite import QueryRewriter
from ragcore.retrieval.rerank import CrossEncoderReranker, parent_expand
from ragcore.settings import get_settings
from ragcore.telemetry.cost import estimate_cost
from ragcore.telemetry.timing import StageTimer

log = get_logger(__name__)


@dataclass(slots=True)
class RetrievalConfig:
    use_query_rewrite: bool = True
    use_hyde: bool = False
    use_rerank: bool = True
    use_parent_expand: bool = True
    bm25_top_k: int = 60
    dense_top_k: int = 60
    fusion_top_k: int = 60
    rerank_top_k: int = 20
    final_top_k: int = 8
    min_rerank_score: float = 0.05
    rrf_k: int = 60
    rrf_weights: dict[str, float] | None = None
    embedding_model: str | None = None
    reranker_model: str | None = None
    llm_model_generation: str | None = None
    llm_model_fast: str | None = None
    chunk_config_hash: str | None = None
    prompt_version: str = PROMPT_VERSION

    @classmethod
    def default(cls) -> RetrievalConfig:
        s = get_settings()
        return cls(
            bm25_top_k=s.retrieval_bm25_top_k,
            dense_top_k=s.retrieval_dense_top_k,
            fusion_top_k=s.retrieval_fusion_k,
            rerank_top_k=s.retrieval_rerank_top_k,
            final_top_k=s.retrieval_final_top_k,
            min_rerank_score=s.retrieval_min_rerank_score,
            embedding_model=s.embedding_model,
            reranker_model=s.reranker_model,
            llm_model_generation=s.llm_model_generation,
            llm_model_fast=s.llm_model_fast,
        )

    def with_overrides(self, **kw: Any) -> RetrievalConfig:
        merged = {**self.__dict__}
        for k, v in kw.items():
            if v is not None:
                if k == "top_k":
                    merged["final_top_k"] = v
                elif k in merged:
                    merged[k] = v
        return RetrievalConfig(**merged)

    def to_dict(self) -> dict[str, Any]:
        return {**self.__dict__}

    def hash(self) -> str:
        payload = json.dumps(self.to_dict(), sort_keys=True, default=str)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]


class OrchestratorEvent(BaseModel):
    """Streamed event for the SSE endpoint."""

    kind: str
    data: dict[str, Any]


@dataclass(slots=True)
class CitationOut:
    n: int
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str | None
    section_path: list[str]
    snippet: str
    score: float

    def model_dump(self) -> dict[str, Any]:
        return {
            "n": self.n,
            "chunk_id": str(self.chunk_id),
            "document_id": str(self.document_id),
            "title": self.title,
            "section_path": self.section_path,
            "snippet": self.snippet,
            "score": self.score,
        }


@dataclass(slots=True)
class OrchestratorResult:
    answer: str
    rewritten: str | None
    citations: list[CitationOut]
    refused: bool
    latency_ms: dict[str, float]
    cost_usd: Decimal
    debug: dict[str, Any] = field(default_factory=dict)


REFUSAL = "I don't have enough information in the indexed corpus to answer this."


class RagOrchestrator:
    def __init__(
        self,
        *,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        config: RetrievalConfig | None = None,
        anthropic: AsyncAnthropic | None = None,
    ) -> None:
        self.session = session
        self.tenant_id = tenant_id
        self.config = config or RetrievalConfig.default()
        self.client = anthropic or AsyncAnthropic(api_key=get_settings().anthropic_api_key.get_secret_value())
        self._rewriter = QueryRewriter(client=self.client)
        self._bm25 = BM25Retriever(session)
        self._dense = DenseRetriever(session)
        self._hybrid = HybridRetriever(
            bm25=self._bm25,
            dense=self._dense,
            fuser=RRFFuser(k=self.config.rrf_k, weights=self.config.rrf_weights),
        )
        self._reranker: CrossEncoderReranker | None = (
            CrossEncoderReranker(self.config.reranker_model) if self.config.use_rerank else None
        )
        self.last_result: OrchestratorResult | None = None

    # ── Stage 1: query understanding ─────────────────────────────────
    async def _understand(self, question: str, timer: StageTimer) -> tuple[str, str | None, dict[str, int]]:
        if not self.config.use_query_rewrite and not self.config.use_hyde:
            return question, None, {"input": 0, "output": 0}
        with timer.stage("understand"):
            rewritten = question
            tokens = {"input": 0, "output": 0}
            if self.config.use_query_rewrite:
                rewritten, t = await self._rewriter.rewrite(question)
                tokens["input"] += t["input"]
                tokens["output"] += t["output"]
            hyde_text: str | None = None
            if self.config.use_hyde:
                hyde_text, t = await self._rewriter.hyde(question)
                tokens["input"] += t["input"]
                tokens["output"] += t["output"]
            return rewritten, hyde_text, tokens

    # ── Stage 2-4: retrieve + fuse + rerank ──────────────────────────
    async def _retrieve(
        self, query: str, hyde_text: str | None, timer: StageTimer
    ) -> tuple[list[RetrievedChunk], dict[str, list[RetrievedChunk]]]:
        with timer.stage("retrieve"):
            primary, raw = await self._hybrid.retrieve(
                query,
                tenant_id=self.tenant_id,
                top_k=self.config.fusion_top_k,
                bm25_top_k=self.config.bm25_top_k,
                dense_top_k=self.config.dense_top_k,
            )

            if hyde_text:
                hyde_results = await self._dense.retrieve(
                    hyde_text, tenant_id=self.tenant_id, top_k=self.config.dense_top_k
                )
                # Tag the source so RRF treats it as another input.
                for r in hyde_results:
                    r.source = "hyde"
                primary = self._hybrid.fuser.fuse(
                    [primary, hyde_results], top_k=self.config.fusion_top_k
                )
                raw["hyde"] = hyde_results
        if self._reranker is not None:
            with timer.stage("rerank"):
                primary = await self._reranker.rerank(
                    query,
                    primary[: self.config.rerank_top_k],
                    top_k=self.config.final_top_k,
                    min_score=self.config.min_rerank_score,
                )
        else:
            primary = primary[: self.config.final_top_k]

        return primary, raw

    async def _expand_parents(self, candidates: list[RetrievedChunk]) -> list[RetrievedChunk]:
        if not self.config.use_parent_expand or not candidates:
            return candidates
        parent_ids = [c.parent_id for c in candidates if c.parent_id]
        if not parent_ids:
            return candidates
        rows = (
            await self.session.execute(select(Chunk.id, Chunk.content).where(Chunk.id.in_(parent_ids)))
        ).all()
        lookup = {r.id: r.content for r in rows}
        return parent_expand(candidates, lookup)

    # ── Stage 5: generation (non-streaming) ──────────────────────────
    async def answer(
        self, question: str, *, history: list[dict[str, str]] | None = None, debug: bool = False
    ) -> OrchestratorResult:
        timer = StageTimer()
        rewritten, hyde_text, rewrite_tokens = await self._understand(question, timer)
        candidates, raw = await self._retrieve(rewritten, hyde_text, timer)
        candidates = await self._expand_parents(candidates)

        if not candidates:
            return self._refuse(rewritten, [], timer, rewrite_tokens, debug, raw)

        ctx_items = [
            {
                "title": c.title or "",
                "section_path": c.section_path,
                "content": c.content,
            }
            for c in candidates
        ]
        ctx_block = render_context_block(ctx_items)
        user_msg = render_user_message(question, ctx_block, history or [])

        with timer.stage("generate"):
            resp = await self.client.messages.create(
                model=self.config.llm_model_generation or get_settings().llm_model_generation,
                max_tokens=900,
                system=[{"type": "text", "text": GENERATION_SYSTEM, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user_msg}],
            )

        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
        validated = extract_and_validate(text, candidates)
        refused = self._should_refuse(validated, candidates)

        return self._finalize(
            rewritten=rewritten,
            answer=REFUSAL if refused else validated.answer,
            validated=validated,
            candidates=candidates,
            timer=timer,
            usage_input=resp.usage.input_tokens + rewrite_tokens["input"],
            usage_output=resp.usage.output_tokens + rewrite_tokens["output"],
            cached=getattr(resp.usage, "cache_read_input_tokens", 0) or 0,
            refused=refused,
            debug=debug,
            raw_retrieval=raw,
        )

    # ── Stage 5: generation (streaming) ──────────────────────────────
    async def answer_stream(
        self, question: str, *, history: list[dict[str, str]] | None = None, debug: bool = False
    ) -> AsyncIterator[OrchestratorEvent]:
        timer = StageTimer()
        rewritten, hyde_text, rewrite_tokens = await self._understand(question, timer)
        candidates, raw = await self._retrieve(rewritten, hyde_text, timer)
        candidates = await self._expand_parents(candidates)

        if not candidates:
            res = self._refuse(rewritten, [], timer, rewrite_tokens, debug, raw)
            self.last_result = res
            yield OrchestratorEvent(kind="meta", data={"citations": [], "rewritten": rewritten})
            yield OrchestratorEvent(kind="token", data={"text": REFUSAL})
            yield OrchestratorEvent(
                kind="done",
                data={
                    "answer": REFUSAL,
                    "citations": [],
                    "latency_ms": res.latency_ms,
                    "cost_usd": str(res.cost_usd),
                    "refused": True,
                },
            )
            return

        ctx_items = [
            {"title": c.title or "", "section_path": c.section_path, "content": c.content}
            for c in candidates
        ]
        ctx_block = render_context_block(ctx_items)
        user_msg = render_user_message(question, ctx_block, history or [])

        # Pre-stream meta event so the UI can show citations while tokens stream.
        yield OrchestratorEvent(
            kind="meta",
            data={
                "rewritten": rewritten,
                "citations": [
                    {
                        "n": i + 1,
                        "chunk_id": str(c.chunk_id),
                        "document_id": str(c.document_id),
                        "title": c.title,
                        "section_path": c.section_path,
                        "snippet": c.content[:300],
                        "score": c.score,
                    }
                    for i, c in enumerate(candidates)
                ],
                "latency_ms_partial": timer.as_dict(),
            },
        )

        with timer.stage("generate"):
            full: list[str] = []
            usage_in = rewrite_tokens["input"]
            usage_out = rewrite_tokens["output"]
            cached = 0
            async with self.client.messages.stream(
                model=self.config.llm_model_generation or get_settings().llm_model_generation,
                max_tokens=900,
                system=[{"type": "text", "text": GENERATION_SYSTEM, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user_msg}],
            ) as stream:
                async for chunk in stream.text_stream:
                    full.append(chunk)
                    yield OrchestratorEvent(kind="token", data={"text": chunk})
                final_msg = await stream.get_final_message()
                usage_in += final_msg.usage.input_tokens
                usage_out += final_msg.usage.output_tokens
                cached = getattr(final_msg.usage, "cache_read_input_tokens", 0) or 0

        text = "".join(full).strip()
        validated = extract_and_validate(text, candidates)
        refused = self._should_refuse(validated, candidates)

        result = self._finalize(
            rewritten=rewritten,
            answer=REFUSAL if refused else validated.answer,
            validated=validated,
            candidates=candidates,
            timer=timer,
            usage_input=usage_in,
            usage_output=usage_out,
            cached=cached,
            refused=refused,
            debug=debug,
            raw_retrieval=raw,
        )
        self.last_result = result

        yield OrchestratorEvent(
            kind="done",
            data={
                "answer": result.answer,
                "citations": [c.model_dump() for c in result.citations],
                "latency_ms": result.latency_ms,
                "cost_usd": str(result.cost_usd),
                "refused": result.refused,
            },
        )

    # ── helpers ──────────────────────────────────────────────────────
    def _should_refuse(
        self, validated: ValidatedAnswer, candidates: list[RetrievedChunk]
    ) -> bool:
        # Refuse if (a) the model already produced the canonical refusal text, OR
        # (b) the answer has zero valid citations, OR
        # (c) the top-1 reranker score is below the threshold AND no answer text.
        if validated.answer.strip().startswith(REFUSAL):
            return True
        if not validated.cited_indices:
            return True
        top = candidates[0] if candidates else None
        if top and top.source == "rerank" and top.raw_score < self.config.min_rerank_score:
            return True
        return False

    def _refuse(
        self,
        rewritten: str,
        candidates: list[RetrievedChunk],
        timer: StageTimer,
        rewrite_tokens: dict[str, int],
        debug: bool,
        raw_retrieval: dict[str, list[RetrievedChunk]],
    ) -> OrchestratorResult:
        log.info("orchestrator.refused", reason="no_candidates")
        cost = estimate_cost(
            self.config.llm_model_fast or get_settings().llm_model_fast,
            input_tokens=rewrite_tokens["input"],
            output_tokens=rewrite_tokens["output"],
        )
        result = OrchestratorResult(
            answer=REFUSAL,
            rewritten=rewritten,
            citations=[],
            refused=True,
            latency_ms=timer.as_dict(),
            cost_usd=cost,
            debug={"raw_retrieval": _summarize_raw(raw_retrieval)} if debug else {},
        )
        self.last_result = result
        return result

    def _finalize(
        self,
        *,
        rewritten: str,
        answer: str,
        validated: ValidatedAnswer,
        candidates: list[RetrievedChunk],
        timer: StageTimer,
        usage_input: int,
        usage_output: int,
        cached: int,
        refused: bool,
        debug: bool,
        raw_retrieval: dict[str, list[RetrievedChunk]],
    ) -> OrchestratorResult:
        cost = estimate_cost(
            self.config.llm_model_generation or get_settings().llm_model_generation,
            input_tokens=usage_input,
            output_tokens=usage_output,
            cached_tokens=cached,
        )
        cite_list = [
            CitationOut(
                n=i,
                chunk_id=candidates[i - 1].chunk_id,
                document_id=candidates[i - 1].document_id,
                title=candidates[i - 1].title,
                section_path=candidates[i - 1].section_path,
                snippet=candidates[i - 1].content[:300],
                score=candidates[i - 1].score,
            )
            for i in (validated.cited_indices or [])
        ]

        debug_payload: dict[str, Any] = {}
        if debug:
            debug_payload = {
                "rewritten": rewritten,
                "raw_retrieval": _summarize_raw(raw_retrieval),
                "uncited_sentences": validated.uncited_sentences,
                "grounded": validated.grounded,
            }

        result = OrchestratorResult(
            answer=answer,
            rewritten=rewritten,
            citations=cite_list,
            refused=refused,
            latency_ms=timer.as_dict(),
            cost_usd=cost,
            debug=debug_payload,
        )
        self.last_result = result
        return result


def _summarize_raw(
    raw: dict[str, list[RetrievedChunk]],
) -> dict[str, list[dict[str, Any]]]:
    return {
        src: [
            {
                "rank": r.rank,
                "score": r.score,
                "chunk_id": str(r.chunk_id),
                "title": r.title,
                "snippet": (r.content or "")[:140],
            }
            for r in items
        ]
        for src, items in raw.items()
    }
