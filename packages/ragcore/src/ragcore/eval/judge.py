"""Custom LLM judge.

Why not only RAGAS? Because:
  • RAGAS is great for faithfulness/relevance, but its prompts churn between versions
  • We want a stable, version-pinned rubric checked into the repo
  • Aggregating over N=3 judge runs reduces nondeterminism

Returns a dict of [0..1] scores per criterion.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass

from anthropic import AsyncAnthropic

from ragcore.logging import get_logger
from ragcore.settings import get_settings

log = get_logger(__name__)

JUDGE_VERSION = "v1.0.0"

JUDGE_SYSTEM = """\
You are a strict, terse evaluator of AI-generated answers grounded in retrieved context.

Score four criteria from 0.0 to 1.0:

1. groundedness:    every factual claim is directly supported by the context.
2. completeness:    the answer addresses all parts of the question that ARE answerable from the context.
3. citation_correct: each [N] cite points at a context item that genuinely supports the claim.
4. conciseness:     no redundancy, marketing language, or filler. Length matches information density.

Return ONLY a JSON object on a single line. No prose. Example:
{"groundedness": 0.9, "completeness": 0.7, "citation_correct": 1.0, "conciseness": 0.8, "rationale": "<= 30 words"}
"""


@dataclass(slots=True)
class JudgeRubric:
    groundedness: float
    completeness: float
    citation_correct: float
    conciseness: float
    rationale: str

    def to_dict(self) -> dict[str, float | str]:
        return {
            "groundedness": self.groundedness,
            "completeness": self.completeness,
            "citation_correct": self.citation_correct,
            "conciseness": self.conciseness,
            "rationale": self.rationale,
        }

    @classmethod
    def average(cls, runs: list[JudgeRubric]) -> JudgeRubric:
        if not runs:
            return JudgeRubric(0.0, 0.0, 0.0, 0.0, "")
        n = float(len(runs))
        return JudgeRubric(
            groundedness=sum(r.groundedness for r in runs) / n,
            completeness=sum(r.completeness for r in runs) / n,
            citation_correct=sum(r.citation_correct for r in runs) / n,
            conciseness=sum(r.conciseness for r in runs) / n,
            rationale=runs[0].rationale,
        )


_JSON_RE = re.compile(r"\{[^{}]*\}", re.DOTALL)


class LLMJudge:
    def __init__(self, *, client: AsyncAnthropic | None = None, n_runs: int = 3, model: str | None = None):
        s = get_settings()
        self.client = client or AsyncAnthropic(api_key=s.anthropic_api_key.get_secret_value())
        self.n_runs = n_runs
        self.model = model or s.llm_model_generation  # judge uses the strongest model

    async def judge(self, *, question: str, answer: str, context_items: list[str]) -> JudgeRubric:
        ctx_block = "\n\n".join(f"[{i + 1}] {c}" for i, c in enumerate(context_items))
        user_msg = (
            f"Question:\n{question}\n\n"
            f"Answer to evaluate:\n{answer}\n\n"
            f"Context:\n{ctx_block}\n\n"
            f"Return ONLY the JSON object."
        )
        rubrics: list[JudgeRubric] = []
        for _ in range(self.n_runs):
            r = await self._one(user_msg)
            if r is not None:
                rubrics.append(r)
        return JudgeRubric.average(rubrics)

    async def _one(self, user: str) -> JudgeRubric | None:
        try:
            resp = await self.client.messages.create(
                model=self.model,
                max_tokens=200,
                system=JUDGE_SYSTEM,
                messages=[{"role": "user", "content": user}],
                temperature=0,
            )
            text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            m = _JSON_RE.search(text)
            if not m:
                return None
            data = json.loads(m.group(0))
            return JudgeRubric(
                groundedness=float(data.get("groundedness", 0.0)),
                completeness=float(data.get("completeness", 0.0)),
                citation_correct=float(data.get("citation_correct", 0.0)),
                conciseness=float(data.get("conciseness", 0.0)),
                rationale=str(data.get("rationale", ""))[:200],
            )
        except Exception as e:
            log.warning("judge.failed", error=str(e))
            return None


async def judge_many(judge: LLMJudge, items: list[dict]) -> list[JudgeRubric]:
    """Concurrent fan-out for an eval-set's worth of items (bounded)."""
    sem = asyncio.Semaphore(4)

    async def _one(item: dict) -> JudgeRubric:
        async with sem:
            return await judge.judge(
                question=item["question"], answer=item["answer"], context_items=item["context_items"]
            )

    return await asyncio.gather(*[_one(it) for it in items])
