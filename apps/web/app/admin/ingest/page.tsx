"use client";

import { useEffect, useState } from "react";
import { apiJson } from "@/lib/api";

type Job = {
  id: string;
  status: string;
  progress: Record<string, unknown>;
  error: string | null;
};

export default function IngestPage() {
  const [query, setQuery] = useState("cat:cs.LG");
  const [max, setMax] = useState(50);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setError(null);
    try {
      const j = await apiJson<Job>("/ingest/arxiv", { query, max_results: max }, "POST");
      setJob(j);
    } catch (e) {
      setError(String(e));
    }
  }

  useEffect(() => {
    if (!job) return;
    if (job.status === "completed" || job.status === "failed") return;
    const t = setInterval(async () => {
      try {
        const j = await apiJson<Job>(`/ingest/${job.id}`);
        setJob(j);
      } catch (e) {
        setError(String(e));
      }
    }, 1500);
    return () => clearInterval(t);
  }, [job]);

  return (
    <div className="space-y-4">
      <div className="bg-panel border border-border rounded-md p-4 space-y-3">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="bg-bg border border-border rounded px-3 py-2 text-sm md:col-span-2"
            placeholder="arXiv query (e.g. cat:cs.LG)"
          />
          <input
            type="number"
            min={1}
            max={10000}
            value={max}
            onChange={(e) => setMax(parseInt(e.target.value))}
            className="bg-bg border border-border rounded px-3 py-2 text-sm"
          />
        </div>
        <button
          onClick={start}
          className="px-3 py-2 bg-accent/20 border border-accent/40 rounded text-sm"
        >
          Start ingestion
        </button>
        {error && <div className="text-danger text-xs">{error}</div>}
      </div>
      {job && (
        <div className="bg-panel border border-border rounded-md p-4 text-sm">
          <div className="flex justify-between">
            <span className="font-mono">{job.id}</span>
            <span
              className={
                job.status === "completed"
                  ? "text-accent"
                  : job.status === "failed"
                    ? "text-danger"
                    : "text-warning"
              }
            >
              {job.status}
            </span>
          </div>
          {job.error && <div className="text-danger text-xs mt-2">{job.error}</div>}
          <pre className="mt-3 bg-bg p-2 rounded overflow-x-auto text-xs">
            {JSON.stringify(job.progress, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
