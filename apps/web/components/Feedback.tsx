"use client";

import { apiJson } from "@/lib/api";
import { useState } from "react";

export function Feedback({ queryId }: { queryId: string }) {
  const [rating, setRating] = useState<-1 | 0 | 1>(0);
  const [sent, setSent] = useState(false);

  async function send(r: -1 | 1) {
    setRating(r);
    try {
      await apiJson("/feedback", { query_id: queryId, rating: r }, "POST");
      setSent(true);
    } catch {
      setSent(false);
    }
  }
  return (
    <span className="ml-auto flex gap-2">
      <button
        onClick={() => send(1)}
        disabled={sent}
        className={rating === 1 ? "text-accent" : "hover:text-text"}
        aria-label="thumbs up"
      >
        👍
      </button>
      <button
        onClick={() => send(-1)}
        disabled={sent}
        className={rating === -1 ? "text-danger" : "hover:text-text"}
        aria-label="thumbs down"
      >
        👎
      </button>
    </span>
  );
}
