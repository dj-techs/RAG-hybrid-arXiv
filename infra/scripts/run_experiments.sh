#!/usr/bin/env bash
# Run all tuning experiments back-to-back. Each writes an eval_runs row;
# the markdown summary is appended to docs/tuning-log.md.
set -euo pipefail

EXPERIMENTS=(
  "baseline.yaml             baseline_full"
  "experiment_dense_only.yaml ablation_dense_only"
  "experiment_bm25_only.yaml  ablation_bm25_only"
  "experiment_no_rerank.yaml  ablation_no_rerank"
  "experiment_hyde_on.yaml    experiment_hyde_on"
)

for spec in "${EXPERIMENTS[@]}"; do
  cfg=${spec%% *}
  name=${spec##* }
  echo "=== ${name} (configs/${cfg}) ==="
  uv run rag eval run --config "configs/${cfg}" --subset full
done

echo "All experiments done. See docs/eval-reports/ and docs/tuning-log.md."
