---
description: Run the smoke eval and report metrics + delta vs baseline.
argument-hint: "[subset=smoke|full] [config=baseline.yaml]"
---

Run a rag-prod evaluation.

Default behavior:

1. Run `uv run rag eval run --config configs/{config}.yaml --subset {subset}`.
2. Pull the most recent prior run with the same `config_hash` and compute deltas for the tracked metrics.
3. Print the result table; flag any tracked metric that moved by ≥ 1pp.

If the user supplies arguments, parse them as `subset=...` and `config=...` (extension `.yaml` optional).

When run without arguments, default to `subset=smoke config=baseline`.

After the run completes, if the threshold gate failed, hand off to the `eval-debug` skill to drill into the worst examples.
