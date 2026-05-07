"""Eval harness.

Loads a JSONL eval set, runs every example through the orchestrator, computes
retrieval (P/R/MRR/nDCG) + custom-judge metrics, persists to ``eval_runs``,
and prints a markdown report under ``docs/eval-reports/``.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select

from ragcore.db.models import EvalExample, EvalRun, Tenant
from ragcore.db.session import get_session_factory
from ragcore.eval.judge import LLMJudge, judge_many
from ragcore.eval.metrics import mean, mrr, ndcg_at_k, precision_at_k, recall_at_k
from ragcore.generate.orchestrator import RagOrchestrator, RetrievalConfig
from ragcore.logging import get_logger

log = get_logger(__name__)


# Subset definitions: which tags belong to ``smoke`` vs ``full``.
SUBSET_LIMITS = {"smoke": 25, "full": None}


@dataclass(slots=True)
class EvalSummary:
    run_id: uuid.UUID
    config_hash: str
    n_examples: int
    metrics: dict[str, float]
    duration_ms: int
    passed: bool = True
    fail_reason: str | None = None
    per_example: list[dict[str, Any]] = field(default_factory=list)


async def load_eval_set(path: Path) -> int:
    """Load a JSONL into the eval_examples table. Idempotent on (question, ground_truth)."""
    factory = get_session_factory()
    n = 0
    async with factory() as session:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            row = json.loads(line)
            existing = (
                await session.execute(
                    select(EvalExample.id).where(EvalExample.question == row["question"])
                )
            ).scalar_one_or_none()
            if existing:
                continue
            session.add(
                EvalExample(
                    id=uuid.uuid4(),
                    question=row["question"],
                    ground_truth=row.get("ground_truth"),
                    expected_chunk_ids=row.get("expected_chunk_ids", []),
                    tags=row.get("tags", []),
                    difficulty=row.get("difficulty"),
                )
            )
            n += 1
        await session.commit()
    log.info("eval.loaded", n=n, path=str(path))
    return n


async def _ensure_tenant(name: str) -> uuid.UUID:
    factory = get_session_factory()
    async with factory() as session:
        row = (
            await session.execute(select(Tenant).where(Tenant.name == name))
        ).scalar_one_or_none()
        if row is None:
            row = Tenant(id=uuid.uuid4(), name=name)
            session.add(row)
            await session.commit()
        return row.id


def _load_config(path: Path) -> RetrievalConfig:
    cfg = RetrievalConfig.default()
    if path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        cfg = cfg.with_overrides(**data)
    return cfg


async def run_eval(
    *,
    config_path: Path,
    subset: str = "smoke",
    threshold: float | None = None,
    tenant_name: str = "default",
    thresholds: dict[str, float] | None = None,
) -> EvalSummary:
    cfg = _load_config(config_path)
    tenant_id = await _ensure_tenant(tenant_name)

    # Load the eval set.
    factory = get_session_factory()
    async with factory() as session:
        rows = (await session.execute(select(EvalExample))).scalars().all()
    if not rows:
        raise RuntimeError("No eval examples loaded — run `rag eval load` first.")
    if subset != "full":
        limit = SUBSET_LIMITS.get(subset)
        if limit:
            rows = rows[:limit]

    log.info("eval.start", n=len(rows), config_hash=cfg.hash(), subset=subset)
    t0 = time.perf_counter()

    # Run orchestrator over each example. Use one session per question to keep
    # connections healthy on long runs.
    per_example: list[dict[str, Any]] = []
    judge_inputs: list[dict[str, Any]] = []

    sem = asyncio.Semaphore(2)  # bounded concurrency vs LLM rate limits

    async def _one(row: EvalExample) -> dict[str, Any]:
        async with sem:
            async with factory() as session:
                orch = RagOrchestrator(session=session, tenant_id=tenant_id, config=cfg)
                result = await orch.answer(row.question)
                retrieved_ids = [str(c.chunk_id) for c in result.citations]
                expected = list(row.expected_chunk_ids or [])
                metrics = {
                    "p_at_5": precision_at_k(retrieved_ids, expected, 5),
                    "p_at_10": precision_at_k(retrieved_ids, expected, 10),
                    "r_at_10": recall_at_k(retrieved_ids, expected, 10),
                    "r_at_20": recall_at_k(retrieved_ids, expected, 20),
                    "mrr": mrr(retrieved_ids, expected),
                    "ndcg_at_10": ndcg_at_k(retrieved_ids, expected, 10),
                }
                judge_input = {
                    "question": row.question,
                    "answer": result.answer,
                    "context_items": [c.snippet for c in result.citations],
                }
                return {
                    "id": str(row.id),
                    "question": row.question,
                    "answer": result.answer,
                    "retrieved": retrieved_ids,
                    "expected": expected,
                    "metrics": metrics,
                    "refused": result.refused,
                    "latency_ms": result.latency_ms,
                    "cost_usd": str(result.cost_usd),
                    "judge_input": judge_input,
                }

    per_example_partials = await asyncio.gather(*[_one(r) for r in rows])

    # LLM judge phase (only for non-refused answers).
    judge = LLMJudge(n_runs=3)
    judge_inputs = [p["judge_input"] for p in per_example_partials if not p["refused"]]
    judge_results = await judge_many(judge, judge_inputs)
    judge_iter = iter(judge_results)
    for p in per_example_partials:
        if not p["refused"]:
            r = next(judge_iter)
            p["judge"] = r.to_dict()
        else:
            p["judge"] = None
        p.pop("judge_input", None)
    per_example = per_example_partials

    # Aggregate.
    metrics_agg: dict[str, float] = {}
    for k in ("p_at_5", "p_at_10", "r_at_10", "r_at_20", "mrr", "ndcg_at_10"):
        metrics_agg[k] = mean([p["metrics"][k] for p in per_example])
    for k in ("groundedness", "completeness", "citation_correct", "conciseness"):
        metrics_agg[f"judge_{k}"] = mean(
            [p["judge"][k] for p in per_example if p.get("judge")]
        )
    metrics_agg["refusal_rate"] = mean([1.0 if p["refused"] else 0.0 for p in per_example])
    metrics_agg["mean_latency_ms"] = mean(
        [float(p["latency_ms"].get("total_ms", 0.0)) for p in per_example]
    )

    duration_ms = int((time.perf_counter() - t0) * 1000)
    run_id = uuid.uuid4()
    git_sha = os.environ.get("GIT_SHA")

    # Persist.
    factory = get_session_factory()
    async with factory() as session:
        session.add(
            EvalRun(
                id=run_id,
                config_hash=cfg.hash(),
                config=cfg.to_dict(),
                metrics=metrics_agg,
                per_example={"items": per_example},
                git_sha=git_sha,
                n_examples=len(per_example),
                duration_ms=duration_ms,
            )
        )
        await session.commit()

    # Markdown report.
    _write_report(run_id, cfg, metrics_agg, per_example, duration_ms, subset)

    summary = EvalSummary(
        run_id=run_id,
        config_hash=cfg.hash(),
        n_examples=len(per_example),
        metrics=metrics_agg,
        duration_ms=duration_ms,
        per_example=per_example,
    )

    # Threshold gate.
    eff_thresholds = thresholds or _default_thresholds()
    if threshold is not None:
        for k in ("p_at_5", "judge_groundedness", "judge_citation_correct"):
            eff_thresholds[k] = threshold
    for k, mn in eff_thresholds.items():
        if metrics_agg.get(k, 0.0) + 1e-9 < mn:
            summary.passed = False
            summary.fail_reason = f"{k}={metrics_agg.get(k):.3f} < {mn:.3f}"
            break

    log.info("eval.done", run_id=str(run_id), passed=summary.passed, **metrics_agg)
    return summary


def _default_thresholds() -> dict[str, float]:
    return {
        "p_at_5": 0.30,
        "judge_groundedness": 0.70,
        "judge_citation_correct": 0.80,
        "refusal_rate": 0.40,  # below this refusal rate
    }


def _write_report(
    run_id: uuid.UUID,
    cfg: RetrievalConfig,
    metrics: dict[str, float],
    per_example: list[dict[str, Any]],
    duration_ms: int,
    subset: str,
) -> None:
    out = Path("docs/eval-reports") / f"{run_id}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append(f"# Eval run `{run_id}`")
    lines.append(f"- subset: **{subset}** · n={len(per_example)} · duration={duration_ms}ms")
    lines.append(f"- config hash: `{cfg.hash()}`")
    lines.append("")
    lines.append("## Metrics")
    lines.append("| metric | value |")
    lines.append("|---|---:|")
    for k, v in metrics.items():
        lines.append(f"| {k} | {v:.4f} |")
    lines.append("")
    lines.append("## Failures (lowest 5 by judge_groundedness)")
    sorted_ex = sorted(
        per_example, key=lambda p: (p.get("judge") or {}).get("groundedness", 0.0)
    )[:5]
    for p in sorted_ex:
        lines.append(f"### Q: {p['question']}")
        lines.append(f"- refused: {p['refused']}  ·  metrics: {p['metrics']}")
        if p.get("judge"):
            lines.append(f"- judge: {p['judge']}")
        lines.append(f"- answer:\n\n```\n{p['answer'][:600]}\n```")
        lines.append("")
    out.write_text("\n".join(lines), encoding="utf-8")
    log.info("eval.report_written", path=str(out))
