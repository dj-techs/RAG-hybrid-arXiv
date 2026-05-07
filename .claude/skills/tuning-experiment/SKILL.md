---
name: tuning-experiment
description: Run a retrieval-tuning experiment end-to-end. Creates an experimental config, runs the eval against it, compares to baseline, and writes a tuning-log.md entry. Never modifies baseline.yaml.
allowed-tools: Bash, Read, Edit, Write
---

# tuning-experiment

Run one before/after experiment and document it.

## Inputs

- `EXP_NAME` — short slug, e.g. `hyde_synthesis`
- `OVERRIDES` — yaml fragment, e.g. `{ use_hyde: true }`

## Steps

1. **Create the config** at `configs/experiment_<EXP_NAME>.yaml`. Inherit nothing — copy the relevant baseline keys explicitly so the file stands alone for reproducibility:

   ```yaml
   # comment: rationale
   use_query_rewrite: true
   use_hyde: true   # overridden
   use_rerank: true
   use_parent_expand: true
   bm25_top_k: 60
   dense_top_k: 60
   final_top_k: 8
   ```

2. **Run baseline eval** (only if no recent baseline run exists):

   ```bash
   uv run rag eval run --config configs/baseline.yaml --subset full
   ```

3. **Run the experiment:**

   ```bash
   uv run rag eval run --config configs/experiment_<EXP_NAME>.yaml --subset full
   ```

4. **Pull both runs from the DB:**

   ```bash
   make psql -- -c "
     SELECT config_hash, n_examples,
            metrics->>'p_at_5'              AS p5,
            metrics->>'r_at_20'             AS r20,
            metrics->>'judge_groundedness'  AS g,
            metrics->>'judge_citation_correct' AS cc,
            metrics->>'mean_latency_ms'     AS lat,
            created_at
     FROM eval_runs ORDER BY created_at DESC LIMIT 4;
   "
   ```

5. **Append a section to `docs/tuning-log.md`** under "## Experiment N — <description>":
   - hypothesis (one sentence)
   - table: baseline | experiment | Δ
   - "what we learned" (≤ 100 words)

6. **Decision:** recommend keep / revert / iterate. If keep, propose a follow-up PR that promotes the config (e.g. flips a default in `RetrievalConfig.default()`).

## Hard rules

- Never modify `configs/baseline.yaml` from this skill.
- Never delete an `eval_runs` row to "redo" — let history accumulate.
- If the experiment regresses `judge_citation_correct` by > 3pp, recommend revert without further iteration.
