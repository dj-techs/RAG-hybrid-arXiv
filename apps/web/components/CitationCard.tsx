"use client";

import { CitationOut } from "@/lib/api";
import { useState } from "react";

export function CitationCard({ c }: { c: CitationOut }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="bg-bg/50 border border-border rounded-md p-2 text-xs hover:border-accent/60">
      <button onClick={() => setOpen((v) => !v)} className="text-left w-full">
        <div className="flex items-center gap-2">
          <span className="font-mono text-accent">[{c.n}]</span>
          <span className="font-medium truncate">{c.title || "(untitled)"}</span>
          <span className="ml-auto text-muted">{(c.score * 100).toFixed(0)}%</span>
        </div>
        {c.section_path?.length ? (
          <div className="text-muted truncate">{c.section_path.join(" · ")}</div>
        ) : null}
      </button>
      {open && (
        <div className="mt-2 text-text/90 whitespace-pre-wrap leading-snug">
          {c.snippet}
        </div>
      )}
    </div>
  );
}
