"""Prompt templates for the generation step.

Pinned. Any change requires a config_hash bump and an eval re-baseline.
"""

from __future__ import annotations

PROMPT_VERSION = "v1.0.0"

GENERATION_SYSTEM = """\
You are a research assistant answering questions strictly from a provided set of \
arXiv ML/AI paper excerpts. Follow these rules without exception:

1. Use ONLY the provided context. Do not rely on outside knowledge.
2. Every factual claim MUST cite at least one source using bracketed numbers \
   matching the context items, e.g. [1], [2], or [1][3].
3. If the context does not support an answer, reply exactly:
   "I don't have enough information in the indexed corpus to answer this."
4. Prefer concise, technically precise prose. No marketing language. Use code \
   blocks for symbols, equations or pseudocode when it aids clarity.
5. Do not include the context items verbatim. Paraphrase and synthesize.
6. Do not produce citations like [Smith 2020] — only the bracketed source numbers.
"""


def render_context_block(items: list[dict[str, str]]) -> str:
    """Render numbered context items the model can cite by index."""
    lines: list[str] = []
    for i, item in enumerate(items, 1):
        title = item.get("title") or "(untitled)"
        section = " · ".join(item.get("section_path") or []) or ""
        head = f"[{i}] {title}" + (f"  ({section})" if section else "")
        lines.append(head)
        lines.append(item["content"].strip())
        lines.append("")
    return "\n".join(lines)


def render_user_message(question: str, context_block: str, history: list[dict[str, str]]) -> str:
    history_str = ""
    if history:
        turns = [f"{t['role'].capitalize()}: {t['content']}" for t in history[-6:]]
        history_str = "Conversation so far:\n" + "\n".join(turns) + "\n\n"
    return (
        f"{history_str}"
        f"Question:\n{question}\n\n"
        f"Context (cite with bracketed numbers):\n{context_block}"
    )
