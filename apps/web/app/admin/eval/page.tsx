"use client";

import { useEffect, useState } from "react";
import { apiJson } from "@/lib/api";

type Run = {
  id: string;
  config_hash: string;
  metrics: Record<string, number | string>;
  n_examples: number;
  duration_ms: number;
  git_sha: string | null;
  created_at: string;
};

const TRACKED = [
  "p_at_5",
  "p_at_10",
  "r_at_20",
  "ndcg_at_10",
  "judge_groundedness",
  "judge_citation_correct",
  "refusal_rate",
];

export default function EvalPage() {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiJson<Run[]>("/eval/runs").then(setRuns).catch((e) => setError(String(e)));
  }, []);

  if (error) return <div className="text-danger">Error: {error}</div>;
  if (!runs) return <div className="text-muted">Loading…</div>;
  if (!runs.length) return <div className="text-muted">No eval runs yet. Run <code>make eval</code>.</div>;

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-muted">
            <th className="text-left p-2">when</th>
            <th className="text-left p-2">config</th>
            <th className="text-right p-2">n</th>
            {TRACKED.map((k) => (
              <th key={k} className="text-right p-2">{k}</th>
            ))}
            <th className="text-right p-2">dur</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id} className="border-t border-border">
              <td className="p-2 font-mono">{new Date(r.created_at).toLocaleString()}</td>
              <td className="p-2 font-mono text-accent">{r.config_hash}</td>
              <td className="p-2 text-right">{r.n_examples}</td>
              {TRACKED.map((k) => {
                const v = r.metrics[k];
                return (
                  <td key={k} className="p-2 text-right font-mono">
                    {typeof v === "number" ? v.toFixed(3) : "—"}
                  </td>
                );
              })}
              <td className="p-2 text-right">{Math.round(r.duration_ms / 1000)}s</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
