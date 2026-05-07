---
name: eval-debug
description: Open a specific eval run, find the worst examples by judge_groundedness, and explain why each failed. Use when an eval-gate CI run fails or the user asks "why did the eval drop". Reads from the eval_runs table and the report markdown under docs/eval-reports/.
allowed-tools: Bash, Read, Glob, Grep
---

# eval-debug

You're debugging a failing or regressed eval run.

## Inputs

- `RUN_ID` (uuid) — preferred. Otherwise fall back to "latest".
- Optional `BASELINE_RUN_ID` for the diff.

## Steps

1. **Locate the run:**
   ```bash
   make psql -- -c "SELECT id, config_hash, metrics, n_examples FROM eval_runs WHERE id::text LIKE '<RUN_ID>%' OR true ORDER BY created_at DESC LIMIT 1;"
   ```

2. **Open the report:**
   ```bash
   ls docs/eval-reports/ | grep <RUN_ID>
   ```
   Read the markdown report. It already contains the bottom-5 by groundedness.

3. **For each bottom-5 example**, classify the failure:
   - **Retrieval miss** — `expected_chunk_ids` not in `retrieved` ⇒ retrieval problem
   - **Bad rerank** — relevant chunk in fused but not in final ⇒ rerank threshold or model
   - **Generation drift** — relevant context retrieved, but answer ungrounded ⇒ prompt or model issue
   - **Out-of-corpus** — no relevant chunks exist ⇒ corpus gap, OR the system *should have* refused

4. **Output a verdict table:**

   | example | failure class | suggested fix |
   |---|---|---|
   | "What is X?" | retrieval miss | ingest more cs.AI papers; raise dense_top_k |

5. **Suggest one config change** the user can A/B in `configs/experiment_<short>.yaml`. Don't edit `baseline.yaml`.

## Hard rules

- Don't run the full eval to "confirm". Use existing reports.
- Don't suggest changes that would lower CI thresholds.
- If you suggest a corpus expansion, hand off to `corpus-curator` rather than ingesting yourself.
