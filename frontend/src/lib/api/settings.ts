// ─── Org Settings API ─────────────────────────────────────────────────────────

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

export interface OrgSettings {
  row_limit?: number | null;
  answer_format?: "bullets" | "paragraph" | "table" | null;
  custom_instructions?: string | null;
  rag_chunking_strategy?: "simple" | "medium" | "semantic" | "complex" | "visual" | null;
  vector_db?: "chroma" | "qdrant" | "milvus" | null;
  reranker_model?: "bge-reranker-v2-m3" | "jina-reranker-v2-base-multilingual" | null;
  embedding_model?: "all-MiniLM-L6-v2" | "bge-large-en-v1.5" | "nomic-embed-text-v1.5" | null;
}

export interface OrgSettingsResponse {
  success: boolean;
  org_id?: string;
  settings?: OrgSettings;
  error?: string;
  message?: string;
}

export const getOrgSettings = (): Promise<OrgSettingsResponse> =>
  authFetch(`${API_BASE}/api/org/settings`);

export const updateOrgSettings = (settings: OrgSettings): Promise<OrgSettingsResponse> =>
  authFetch(`${API_BASE}/api/org/settings`, { method: "POST", body: JSON.stringify(settings) });
