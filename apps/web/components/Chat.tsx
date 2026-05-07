"use client";

import { useEffect, useRef, useState } from "react";
import { CitationOut, streamQuery, getApiKey } from "@/lib/api";
import { CitationCard } from "./CitationCard";
import { RetrievalDebugPanel } from "./RetrievalDebugPanel";
import { Feedback } from "./Feedback";
import { ApiKeyBar } from "./ApiKeyBar";
import { cn } from "@/lib/cn";

type Turn = {
  role: "user" | "assistant";
  content: string;
  citations?: CitationOut[];
  latency_ms?: Record<string, number>;
  cost_usd?: string;
  refused?: boolean;
  query_id?: string;
};

export function Chat() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [debug, setDebug] = useState(false);
  const [hasKey, setHasKey] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setHasKey(Boolean(getApiKey()));
  }, []);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [turns]);

  async function send() {
    const q = draft.trim();
    if (!q || busy) return;
    setBusy(true);
    setDraft("");
    setTurns((t) => [...t, { role: "user", content: q }, { role: "assistant", content: "" }]);

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const history = turns.map((t) => ({ role: t.role, content: t.content }));
      let assistantText = "";
      let citations: CitationOut[] = [];

      for await (const evt of streamQuery({ question: q, history, debug, signal: controller.signal })) {
        if (evt.kind === "meta") {
          citations = evt.data.citations;
          setTurns((t) => {
            const next = [...t];
            next[next.length - 1] = { ...next[next.length - 1], citations };
            return next;
          });
        } else if (evt.kind === "token") {
          assistantText += evt.data.text;
          setTurns((t) => {
            const next = [...t];
            next[next.length - 1] = { ...next[next.length - 1], content: assistantText };
            return next;
          });
        } else if (evt.kind === "done") {
          setTurns((t) => {
            const next = [...t];
            next[next.length - 1] = {
              ...next[next.length - 1],
              content: evt.data.answer,
              citations: evt.data.citations,
              latency_ms: evt.data.latency_ms,
              cost_usd: evt.data.cost_usd,
              refused: evt.data.refused,
            };
            return next;
          });
        } else if (evt.kind === "error") {
          setTurns((t) => {
            const next = [...t];
            next[next.length - 1] = {
              ...next[next.length - 1],
              content: `**Error:** ${evt.data.message}`,
            };
            return next;
          });
        }
      }
    } catch (e: any) {
      if (e.name !== "AbortError") {
        setTurns((t) => {
          const next = [...t];
          next[next.length - 1] = {
            ...next[next.length - 1],
            content: `**Error:** ${e.message ?? e}`,
          };
          return next;
        });
      }
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }

  function stop() {
    abortRef.current?.abort();
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-6">
      <div className="space-y-4">
        <ApiKeyBar onChange={() => setHasKey(Boolean(getApiKey()))} />

        <div
          ref={scrollRef}
          className="bg-panel border border-border rounded-md min-h-[400px] max-h-[68vh] overflow-y-auto p-4 space-y-4"
        >
          {turns.length === 0 && (
            <div className="text-muted text-sm">
              Ask anything about the indexed arXiv ML/AI corpus. Answers must cite their sources.
            </div>
          )}
          {turns.map((t, i) => (
            <div key={i} className={cn("flex", t.role === "user" ? "justify-end" : "")}>
              <div
                className={cn(
                  "max-w-[80%] rounded-md p-3 text-[15px] markdown",
                  t.role === "user"
                    ? "bg-accent/20 border border-accent/40"
                    : "bg-panel border border-border",
                )}
              >
                <div className="whitespace-pre-wrap">{t.content || (busy && i === turns.length - 1 ? "…" : "")}</div>
                {t.role === "assistant" && t.citations && t.citations.length > 0 && (
                  <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {t.citations.map((c) => (
                      <CitationCard key={c.chunk_id} c={c} />
                    ))}
                  </div>
                )}
                {t.role === "assistant" && t.latency_ms && (
                  <div className="mt-2 text-xs text-muted flex flex-wrap gap-3">
                    <span>total {Math.round(t.latency_ms.total_ms || 0)}ms</span>
                    {Object.entries(t.latency_ms).filter(([k]) => k !== "total_ms").map(([k, v]) => (
                      <span key={k}>
                        {k} {Math.round(Number(v))}ms
                      </span>
                    ))}
                    {t.cost_usd && <span>${t.cost_usd}</span>}
                    {t.refused && <span className="text-warning">refused</span>}
                    {t.query_id && <Feedback queryId={t.query_id} />}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>

        <div className="flex gap-2">
          <input
            className="flex-1 bg-panel border border-border rounded-md px-3 py-2 outline-none focus:border-accent"
            placeholder={hasKey ? "Ask a question…" : "Set an API key first"}
            disabled={!hasKey || busy}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
          />
          {busy ? (
            <button onClick={stop} className="px-4 py-2 bg-danger/20 border border-danger/40 rounded-md">
              Stop
            </button>
          ) : (
            <button onClick={send} disabled={!draft.trim() || !hasKey} className="px-4 py-2 bg-accent/20 border border-accent/40 rounded-md disabled:opacity-50">
              Send
            </button>
          )}
        </div>

        <label className="text-sm text-muted flex items-center gap-2">
          <input type="checkbox" checked={debug} onChange={(e) => setDebug(e.target.checked)} />
          Show retrieval debug panel
        </label>
      </div>

      <aside className="space-y-3">
        <div className="text-sm text-muted">Latest retrieval debug</div>
        <RetrievalDebugPanel turn={turns.findLast?.((t) => t.role === "assistant")} enabled={debug} />
      </aside>
    </div>
  );
}
