"use client";

import { useEffect, useState } from "react";
import { getApiKey, setApiKey } from "@/lib/api";

export function ApiKeyBar({ onChange }: { onChange?: () => void }) {
  const [present, setPresent] = useState(false);
  const [draft, setDraft] = useState("");

  useEffect(() => {
    setPresent(Boolean(getApiKey()));
  }, []);

  function save() {
    if (!draft.trim()) return;
    setApiKey(draft.trim());
    setDraft("");
    setPresent(true);
    onChange?.();
  }

  function clear() {
    document.cookie = "rag_api_key=; path=/; Max-Age=0";
    setPresent(false);
    onChange?.();
  }

  if (present) {
    return (
      <div className="text-xs text-muted flex items-center gap-3">
        <span>API key set</span>
        <button onClick={clear} className="underline hover:text-text">clear</button>
      </div>
    );
  }
  return (
    <div className="bg-panel border border-border rounded-md p-3 flex gap-2 items-center">
      <input
        type="password"
        placeholder="Paste API key (prefix.secret)"
        className="flex-1 bg-bg border border-border rounded px-2 py-1 text-sm outline-none"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && save()}
      />
      <button onClick={save} className="px-3 py-1 bg-accent/20 border border-accent/40 rounded text-sm">
        Save
      </button>
    </div>
  );
}
