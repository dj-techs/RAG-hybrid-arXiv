"""Citation extraction + validation.

The generator writes ``[N]`` markers; we map them back to retrieved chunks and
validate that every claim has at least one citation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ragcore.retrieval.base import RetrievedChunk

CITE_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


@dataclass(slots=True)
class ValidatedAnswer:
    answer: str
    cited_indices: list[int]              # the unique 1-indexed sources actually cited
    used_citations: list[RetrievedChunk]  # the corresponding RetrievedChunk objects (in order)
    uncited_sentences: list[str]          # sentences that contained factual claims but no citation
    grounded: bool                        # True iff every factual sentence has a citation


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _looks_factual(sentence: str) -> bool:
    s = sentence.strip().lower()
    if not s or len(s) < 8:
        return False
    if s.startswith(("i don't", "i do not")):
        return False
    if "?" in s:  # questions aren't claims
        return False
    return True


def extract_and_validate(answer: str, context_items: list[RetrievedChunk]) -> ValidatedAnswer:
    """Walk the answer, pull cite markers, drop invalid ones, flag ungrounded sentences."""
    valid_idx_range = set(range(1, len(context_items) + 1))
    cited_set: set[int] = set()
    cleaned_answer = answer

    for match in CITE_RE.finditer(answer):
        nums = [int(x) for x in re.split(r"\s*,\s*", match.group(1))]
        keep = [n for n in nums if n in valid_idx_range]
        if not keep:
            cleaned_answer = cleaned_answer.replace(match.group(0), "")
        else:
            cited_set.update(keep)
            if keep != nums:
                cleaned_answer = cleaned_answer.replace(
                    match.group(0), "[" + ",".join(str(n) for n in keep) + "]"
                )

    cited_indices = sorted(cited_set)
    used_citations = [context_items[i - 1] for i in cited_indices]

    uncited: list[str] = []
    for sentence in _split_sentences(cleaned_answer):
        if not _looks_factual(sentence):
            continue
        if not CITE_RE.search(sentence):
            uncited.append(sentence)

    grounded = bool(cited_indices) and len(uncited) == 0

    return ValidatedAnswer(
        answer=cleaned_answer.strip(),
        cited_indices=cited_indices,
        used_citations=used_citations,
        uncited_sentences=uncited,
        grounded=grounded,
    )
