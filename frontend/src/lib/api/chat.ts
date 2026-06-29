// ─── Chat / Query API ─────────────────────────────────────────────────────────

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000";

async function authFetch<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(options?.headers ?? {}) },
    ...options,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body?.error || body?.message || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export interface QueryRequest {
  query: string;
  user_id?: string;
  org_id?: string;
  db_id?: string;
  db_type?: string;
  schema_name?: string;
  session_id?: string;
  conversation_id?: string;
  message_id?: string;
}

export interface QueryResponse {
  success: boolean;
  answer?: string;
  sql?: string;
  data?: Record<string, unknown>[];
  understanding?: string | Record<string, any>;
  query_type?: string;
  markdown_type?: string;
  visualizations?: string[];
  follow_up_questions?: string[];
  conversation_id?: string;
  message?: string;
  steps?: any[];
  duration?: number;
  user_message_id?: string;
  assistant_message_id?: string;
}

export const chatQuery = (body: QueryRequest): Promise<QueryResponse> =>
  authFetch(`${API_BASE}/query`, { method: "POST", body: JSON.stringify(body) });

export type StreamEvent =
  | { type: "open" }
  | { type: "progress"; step: string; label: string; status: "start" | "done" | "retry";[k: string]: unknown }
  | { type: "final"; result: QueryResponse & Record<string, unknown> }
  | { type: "error"; message: string }
  | { type: "done" };

/**
 * POSTs a chat query and streams Server-Sent Events from the backend.
 * Calls `onEvent` for every parsed event. Resolves with the final
 * `QueryResponse` (from the "final" event) once the stream ends.
 */
export async function chatQueryStream(
  body: QueryRequest,
  onEvent: (evt: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<QueryResponse> {
  const res = await fetch(`${API_BASE}/query/stream`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
    body: JSON.stringify(body),
    signal,
  });

  if (!res.ok || !res.body) {
    const txt = await res.text().catch(() => "");
    throw new Error(txt || `HTTP ${res.status}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buf = "";
  let finalResult: QueryResponse | null = null;

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    let sepIdx: number;
    while ((sepIdx = buf.indexOf("\n\n")) !== -1) {
      const raw = buf.slice(0, sepIdx);
      buf = buf.slice(sepIdx + 2);

      const dataLines = raw
        .split("\n")
        .filter(l => l.startsWith("data:"))
        .map(l => l.slice(5).trim());
      if (dataLines.length === 0) continue;

      const payload = dataLines.join("\n");
      try {
        const evt = JSON.parse(payload) as StreamEvent;
        onEvent(evt);
        if (evt.type === "final") finalResult = evt.result;
        if (evt.type === "error") throw new Error(evt.message);
      } catch (e) {
        if (e instanceof SyntaxError) continue;
        throw e;
      }
    }
  }

  if (!finalResult) throw new Error("Stream ended without a final result");
  return finalResult;
}

// ── Schema (vector-store) ────────────────────────────────────────────────────

export interface SyncSchemaRequest {
  org_id?: string;
  db_id?: string;
}

export interface SyncSchemaResponse {
  success: boolean;
  message?: string;
  org_id?: string;
  db_id?: string;
}

export const syncSchema = (body: SyncSchemaRequest): Promise<SyncSchemaResponse> =>
  authFetch(`${API_BASE}/sync-schema`, { method: "POST", body: JSON.stringify(body) });

export interface InspectSchemaResponse {
  success: boolean;
  tables: { table_name: string; org_id: string; db_id: string; table_details: Record<string, unknown> }[];
  count: number;
}

export const inspectSchema = (org_id = "default", db_id = "default"): Promise<InspectSchemaResponse> =>
  authFetch(`${API_BASE}/inspect-schema?org_id=${encodeURIComponent(org_id)}&db_id=${encodeURIComponent(db_id)}&include_details=true`);

export const resetSchema = (body: { org_id: string; db_id: string }): Promise<SyncSchemaResponse> =>
  authFetch(`${API_BASE}/reset-schema`, { method: "POST", body: JSON.stringify(body) });
