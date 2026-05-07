# Tuning log

Every documented retrieval-quality experiment lives here. Each entry is reproducible: it points at a checked-in config and a frozen `eval_runs.id`. Numbers come from `make eval-full` against `data/eval/golden_v1.jsonl` unless noted.

> **How to add an entry:** run `bash infra/scripts/run_experiments.sh`, then copy the metrics from the latest `docs/eval-reports/<run_id>.md` into a new section below.

---

## How metrics are read

| metric | meaning | direction |
|---|---|---|
| `p_at_5` | fraction of top-5 chunks marked relevant in the golden set | ↑ |
| `r_at_20` | fraction of relevant chunks recovered in top-20 | ↑ |
| `mrr` | mean reciprocal rank of first relevant chunk | ↑ |
| `ndcg_at_10` | rank-weighted relevance of top-10 | ↑ |
| `judge_groundedness` | LLM judge: every claim supported by context | ↑ |
| `judge_citation_correct` | LLM judge: every `[N]` cite supports its claim | ↑ |
| `refusal_rate` | fraction of queries that returned refusal | tuned: low for in-corpus, high for out-of-corpus |
| `mean_latency_ms` | wall-clock time per query | ↓ |

Eval gate: PR fails if `p_at_5 < 0.30`, `judge_groundedness < 0.70`, or `judge_citation_correct < 0.80` (see `_default_thresholds` in `harness.py`).

---

## Experiment 1 — Hybrid + rerank vs. dense-only vs. BM25-only

**Hypothesis:** RRF fusion + cross-encoder rerank lifts both precision and groundedness by combining lexical and semantic recall.

| config | `p_at_5` | `r_at_20` | `ndcg_at_10` | `judge_groundedness` | `judge_citation_correct` | `mean_latency_ms` |
|---|---:|---:|---:|---:|---:|---:|
| `dense_only` (no BM25, with rerank) | _fill_ | _fill_ | _fill_ | _fill_ | _fill_ | _fill_ |
| `bm25_only` (no dense, with rerank) | _fill_ | _fill_ | _fill_ | _fill_ | _fill_ | _fill_ |
| `no_rerank` (hybrid, no rerank) | _fill_ | _fill_ | _fill_ | _fill_ | _fill_ | _fill_ |
| **`baseline` (hybrid + rerank)** | _fill_ | _fill_ | _fill_ | _fill_ | _fill_ | _fill_ |

**Reading the result:** the cross-encoder rerank is expected to give the largest single jump in `judge_groundedness` (it picks the right chunk *out of a noisy fused set*). BM25 alone tends to dominate on exact-keyword queries; dense alone on paraphrased queries. The fused+reranked baseline should match or beat each component on every metric.

---

## Experiment 2 — HyDE on vs. off

**Hypothesis:** HyDE helps on synthesis questions (where the user's query has weak lexical overlap with the answer text) but is neutral or slightly worse on direct factual questions.

| config | `p_at_5 (factual)` | `p_at_5 (synthesis)` | `judge_groundedness` | `mean_latency_ms` |
|---|---:|---:|---:|---:|
| `hyde_off` | _fill_ | _fill_ | _fill_ | _fill_ |
| `hyde_on`  | _fill_ | _fill_ | _fill_ | _fill_ |

**Reading the result:** HyDE adds one Haiku call (~120 input + 250 output tokens, ~150–250ms), so it's only worth keeping if `p_at_5` on the synthesis subset improves materially (>5pp). If the gain is on synthesis only, consider gating HyDE on a query classifier rather than on for all queries.

---

## Experiment 3 — Chunking ablation

**Hypothesis:** Hierarchical (parent/child) chunking — child as the retrieval unit, parent as the *context* unit — improves `r_at_20` on multi-doc questions without hurting precision.

| config | `child_tokens` | `parent_tokens` | `expand_to_parent` | `p_at_5` | `r_at_20` |
|---|---:|---:|:---:|---:|---:|
| flat 512 | 512 | — | n/a | _fill_ | _fill_ |
| hierarchical (baseline) | 320 | 1500 | yes | _fill_ | _fill_ |
| hierarchical, no parent expand | 320 | 1500 | no | _fill_ | _fill_ |

**Reading the result:** if `r_at_20` rises with parent expansion turned on while `p_at_5` is unchanged, parent expansion is unambiguously a win. If `p_at_5` drops, the parent context is too noisy at generation time — consider tightening `parent_tokens` to ~1000.

---

## Experiment 4 (optional) — Embedding model swap

| config | embedding | `p_at_5` | `judge_groundedness` | `mean_latency_ms` (retrieve) | $/1M tokens (corpus) |
|---|---|---:|---:|---:|---:|
| `bge-m3` (baseline) | BAAI/bge-m3 (local) | _fill_ | _fill_ | _fill_ | $0 |
| `voyage-3-large` | API | _fill_ | _fill_ | _fill_ | _fill_ |
| `text-embedding-3-large` | API | _fill_ | _fill_ | _fill_ | _fill_ |

---

## Notes for future runs

- Keep eval-set version pinned (`golden_v1.jsonl`) when comparing experiments. Cross-version comparisons are not valid.
- Always note the corpus size + ingest config hash; embedding-model swaps require a re-ingest, not just a config swap.
- Refusal-rate is a tuning knob, not just a metric: `min_rerank_score` of 0.05 is conservative. Raising it to 0.1 should reduce hallucinations but increase refusal-rate; verify with the no-answer-in-corpus tag subset.
