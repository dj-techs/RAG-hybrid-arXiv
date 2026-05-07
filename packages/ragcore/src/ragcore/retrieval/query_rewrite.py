"""Query understanding: rewrite + HyDE.

Both are powered by ``Haiku 4.5`` for cost/latency. Disabled by default at the
config level so ablations are easy.
"""

from __future__ import annotations

from dataclasses import dataclass

from anthropic import AsyncAnthropic

from ragcore.logging import get_logger
from ragcore.settings import get_settings

log = get_logger(__name__)


REWRITE_SYSTEM = """\
You rewrite user questions for retrieval over a corpus of arXiv ML/AI papers.

Output a single line: a self-contained, keyword-rich rewrite that preserves the
original intent. Do NOT add facts. Do NOT answer. Do NOT explain. If the original
is already optimal, return it unchanged.\
"""

HYDE_SYSTEM = """\
You write a brief, plausible passage that answers the user's question, as if
quoting an arXiv ML paper. Stay technically grounded but DO NOT invent specific
numbers, dataset names, or author names — use neutral phrasing like "prior
work shows..." or "the proposed method...". 3-4 sentences. No preamble.\
"""


@dataclass(slots=True)
class QueryUnderstanding:
    original: str
    rewritten: str | None = None
    hyde: str | None = None
    cost_input_tokens: int = 0
    cost_output_tokens: int = 0


class QueryRewriter:
    def __init__(self, client: AsyncAnthropic | None = None) -> None:
        s = get_settings()
        self.client = client or AsyncAnthropic(api_key=s.anthropic_api_key.get_secret_value())
        self.model = s.llm_model_fast

    async def rewrite(self, question: str) -> tuple[str, dict[str, int]]:
        resp = await self.client.messages.create(
            model=self.model,
            max_tokens=120,
            system=REWRITE_SYSTEM,
            messages=[{"role": "user", "content": question}],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
        return (text or question), {"input": resp.usage.input_tokens, "output": resp.usage.output_tokens}

    async def hyde(self, question: str) -> tuple[str, dict[str, int]]:
        resp = await self.client.messages.create(
            model=self.model,
            max_tokens=300,
            system=HYDE_SYSTEM,
            messages=[{"role": "user", "content": question}],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
        return text, {"input": resp.usage.input_tokens, "output": resp.usage.output_tokens}
