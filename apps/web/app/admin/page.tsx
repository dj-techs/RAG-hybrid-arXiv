"use client";

import { useEffect, useState } from "react";
import { apiJson } from "@/lib/api";

type Stats = {
  documents: number;
  chunks: number;
  queries_24h: number;
  avg_latency_ms_24h: number | null;
  feedback_positive: number;
  feedback_negative: number;
};

export default function AdminPage() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiJson<Stats>("/admin/stats").then(setStats).catch((e) => setError(String(e)));
  }, []);

  if (error) return <div className="text-danger">Error: {error}</div>;
  if (!stats) return <div className="text-muted">Loading…</div>;

  return (
    <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
      <Card label="Documents" value={stats.documents.toLocaleString()} />
      <Card label="Chunks" value={stats.chunks.toLocaleString()} />
      <Card label="Queries (24h)" value={stats.queries_24h.toLocaleString()} />
      <Card
        label="Avg latency (24h)"
        value={stats.avg_latency_ms_24h ? `${Math.round(stats.avg_latency_ms_24h)}ms` : "—"}
      />
      <Card label="👍 feedback" value={stats.feedback_positive.toLocaleString()} />
      <Card label="👎 feedback" value={stats.feedback_negative.toLocaleString()} />
    </div>
  );
}

function Card({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-panel border border-border rounded-md p-4">
      <div className="text-muted text-xs">{label}</div>
      <div className="text-2xl font-mono mt-1">{value}</div>
    </div>
  );
}
