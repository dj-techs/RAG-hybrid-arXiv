# Eval sets

Golden Q/A sets used by the eval harness. Each entry:

```json
{
  "question": "...",
  "ground_truth": "...",                 // reference answer (optional)
  "expected_chunk_ids": ["..."],         // optional: known-relevant chunk UUIDs
  "tags": ["concept", "synthesis"],      // arbitrary; tags drive subset selection
  "difficulty": "easy|medium|hard"
}
```

## Files

- `golden_v1.jsonl` — 25 hand-curated questions covering concept, factual, synthesis,
  multi-doc, and no-answer-in-corpus cases. Doubles as the CI smoke set.

## How to extend

1. Sample a few hundred chunks stratified by document/section.
2. Generate candidate Q/A pairs with `claude-sonnet`:
   *"Given this chunk, write a question whose answer requires this chunk. Then write the answer."*
3. Manually accept/reject (target ~50% kept).
4. Add hard cases by hand:
   - Multi-doc synthesis (10 ideal)
   - No-answer-in-corpus (10 ideal)
   - Paraphrase-resistant ("explain X without using its name")
5. Add to `golden_v1.jsonl`. **Versioning:** never edit existing rows in place — create
   `golden_v2.jsonl` for incompatible changes so eval-run comparisons remain stable.
