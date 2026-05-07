# ADR-0003 — Strict citation contract & refusal policy

**Status:** accepted (2026-05-06)

## Context

The whole value of a RAG system over a paid LLM is **groundedness in a known corpus**. If a question can be answered without retrieval, the user could have asked the LLM directly. So the contract for our generator is:

- Every factual claim cites at least one retrieved chunk (`[N]`).
- If retrieval is too weak, the system refuses rather than guesses.

## Decision

1. **Prompt-level**: the generation system prompt mandates `[N]` citations for every claim, with the refusal text spelled out verbatim.
2. **Code-level**: `extract_and_validate` parses the streamed answer, drops invalid `[N]` markers, and flags any factual sentence without a citation as ungrounded.
3. **Refusal triggers**: zero candidates from retrieval, OR zero valid citations in the answer, OR the top reranker score below `min_rerank_score`.
4. **CI gate**: `judge_citation_correct` ≥ 0.80 and `judge_groundedness` ≥ 0.70.

## Consequences

**Positive**
- Hallucinations are a contract violation, not a quality issue. They are detectable in code and scored by the LLM judge.
- Refusal is a first-class output, not an embarrassment. The eval set deliberately includes "no-answer-in-corpus" examples to verify the system refuses on them.
- Citations become a UX feature: the frontend renders them as cards.

**Negative**
- `min_rerank_score` is a hyperparameter that needs tuning per corpus. Too low → hallucinations slip through; too high → over-refusal. Default 0.05 is conservative.
- The refusal text is hard-coded in `prompts.py` and `orchestrator.py`. Changing it requires a coordinated update.

## Revisit if

- The judge metric for citation correctness saturates near 1.0 — we can probably relax the threshold.
- Over-refusal becomes a complaint pattern in feedback (negative `feedback.rating` correlated with refusal answers).
