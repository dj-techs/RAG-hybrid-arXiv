"use client";

import { CitationOut } from "@/lib/api";

type Turn = { citations?: CitationOut[]; latency_ms?: Record<string, number> } | undefined;

export function RetrievalDebugPanel({ turn, enabled }: { turn?: Turn; enabled: boolean }) {
  if (!enabled) {
    return <div className="text-muted text-xs">Toggle the checkbox below the input to inspect each retrieval stage.</div>;
  }
  if (!turn || !turn.citations) {
    return <div className="text-muted text-xs">Run a query to see retrieval details.</div>;
  }
  return (
    <div className="space-y-2">
      {turn.latency_ms && (
        <div className="bg-panel border border-border rounded-md p-3 text-xs">
          <div className="text-muted mb-1">Latency by stage</div>
          {Object.entries(turn.latency_ms).map(([k, v]) => (
            <div key={k} className="flex justify-between">
              <span>{k}</span>
              <span className="font-mono">{Math.round(Number(v))}ms</span>
            </div>
          ))}
        </div>
      )}
      <div className="bg-panel border border-border rounded-md p-3 text-xs space-y-2">
        <div className="text-muted">Final ranked context</div>
        {turn.citations.map((c) => (
          <div key={c.chunk_id} className="border-t border-border pt-2 first:border-0 first:pt-0">
            <div className="flex justify-between">
              <span className="font-mono text-accent">[{c.n}]</span>
              <span>{(c.score * 100).toFixed(0)}%</span>
            </div>
            <div className="truncate">{c.title}</div>
            <div className="text-muted truncate">{c.section_path?.join(" · ")}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
