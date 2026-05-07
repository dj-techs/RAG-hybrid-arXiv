/* Tiny API client. Reads ``X-API-Key`` from a cookie set by the user via the
   ``Set API key`` button in the UI. All endpoints under ``/api/*`` are rewritten
   to the FastAPI service via next.config.ts. */

const API_KEY_COOKIE = "rag_api_key";

export function getApiKey(): string | null {
  if (typeof document === "undefined") return null;
  const m = document.cookie.match(new RegExp(`${API_KEY_COOKIE}=([^;]+)`));
  return m ? decodeURIComponent(m[1]) : null;
}

export function setApiKey(key: string) {
  if (typeof document === "undefined") return;
  document.cookie = `${API_KEY_COOKIE}=${encodeURIComponent(key)}; path=/; SameSite=Strict; Max-Age=${60 * 60 * 24 * 30}`;
}

function headers(): HeadersInit {
  const h: Record<string, string> = { "Content-Type": "application/json" };
  const key = getApiKey();
  if (key) h["X-API-Key"] = key;
  return h;
}

export async function apiJson<T>(path: string, body?: unknown, method: string = "GET"): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: headers(),
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail: string;
    try {
      const j = await res.json();
      detail = j.error || JSON.stringify(j);
    } catch {
      detail = await res.text();
    }
    throw new Error(`${res.status} ${detail}`);
  }
  return (await res.json()) as T;
}

export type CitationOut = {
  n: number;
  chunk_id: string;
  document_id: string;
  title: string | null;
  section_path: string[];
  snippet: string;
  score: number;
};

export type StreamEvent =
  | { kind: "meta"; data: { rewritten: string | null; citations: CitationOut[] } }
  | { kind: "token"; data: { text: string } }
  | {
      kind: "done";
      data: {
        answer: string;
        citations: CitationOut[];
        latency_ms: Record<string, number>;
        cost_usd: string;
        refused: boolean;
      };
    }
  | { kind: "error"; data: { message: string; code?: string } };

export async function* streamQuery(opts: {
  question: string;
  history?: { role: string; content: string }[];
  debug?: boolean;
  signal?: AbortSignal;
}): AsyncGenerator<StreamEvent> {
  const res = await fetch("/api/query/stream", {
    method: "POST",
    headers: headers(),
    body: JSON.stringify({
      question: opts.question,
      history: opts.history ?? [],
      debug: opts.debug ?? false,
    }),
    signal: opts.signal,
  });
  if (!res.ok || !res.body) {
    throw new Error(`stream failed: ${res.status}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      const event = parseSseBlock(block);
      if (event) yield event;
    }
  }
}

function parseSseBlock(block: string): StreamEvent | null {
  let kind = "message";
  const dataLines: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) kind = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }
  if (!dataLines.length) return null;
  try {
    const data = JSON.parse(dataLines.join("\n"));
    return { kind, data } as StreamEvent;
  } catch {
    return null;
  }
}
