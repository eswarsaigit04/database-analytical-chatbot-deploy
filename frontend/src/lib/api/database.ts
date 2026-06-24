// ─── Database Management API ──────────────────────────────────────────────────

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000";

// Request deduplication: if identical requests are made within 100ms, return cached result
const requestCache = new Map<string, { promise: Promise<any>; timestamp: number }>();
const CACHE_TTL = 100; // milliseconds

async function authFetch<T>(url: string, options?: RequestInit): Promise<T> {
  // For GET requests, use caching to avoid duplicates (e.g., from React StrictMode or multiple effects)
  const isGetRequest = !options || options.method === "GET" || options.method === undefined;
  const cacheKey = isGetRequest ? `${options?.method ?? "GET"}:${url}` : null;

  // Check if identical request is in-flight
  if (cacheKey && requestCache.has(cacheKey)) {
    const cached = requestCache.get(cacheKey)!;
    if (Date.now() - cached.timestamp < CACHE_TTL) {
      return cached.promise as Promise<T>;
    }
    requestCache.delete(cacheKey);
  }

  const fetchPromise = (async () => {
    let res: Response;
    try {
      res = await fetch(url, {
        credentials: "include",
        headers: { "Content-Type": "application/json", ...(options?.headers ?? {}) },
        ...options,
      });
    } catch (err) {
      throw new Error(
        err instanceof TypeError
          ? "Unable to reach the server. Check your network connection."
          : `Request failed: ${String(err)}`
      );
    }

    if (!res.ok) {
      let message = `HTTP ${res.status}`;
      try {
        const body = await res.json();
        message = body?.error || body?.message || message;
      } catch {
        // response body is not JSON — keep the HTTP status message
      }
      throw new Error(message);
    }

    try {
      return (await res.json()) as T;
    } catch {
      throw new Error("Server returned an unexpected response. Please try again.");
    }
  })();

  // Cache the promise for GET requests
  if (cacheKey) {
    requestCache.set(cacheKey, { promise: fetchPromise, timestamp: Date.now() });
  }

  return fetchPromise;
}

export interface DBCredentials {
  db_type: string;
  host: string;
  port: number;
  database_name: string;
  username: string;
  password: string;
  ssl_mode?: boolean;
}

export interface TestConnectionResponse {
  success: boolean;
  message?: string;
  error?: string;
}

export const testConnection = (body: DBCredentials): Promise<TestConnectionResponse> =>
  authFetch(`${API_BASE}/api/db/test-connection`, { method: "POST", body: JSON.stringify(body) });

export interface GetSchemasResponse {
  success: boolean;
  schemas: string[];
  provider: string;
}

export const getSchemas = (body: DBCredentials): Promise<GetSchemasResponse> =>
  authFetch(`${API_BASE}/api/db/get-schemas`, { method: "POST", body: JSON.stringify(body) });

export interface RegisterDBRequest extends DBCredentials {
  org_id: string;
  display_name: string;
  schema_name?: string;
  provider?: string;
}

export interface RegisterDBResponse {
  success: boolean;
  db_id?: string;
  status?: string;
  error?: string;
}

export const registerDatabase = (body: RegisterDBRequest): Promise<RegisterDBResponse> =>
  authFetch(`${API_BASE}/api/db/register`, { method: "POST", body: JSON.stringify(body) });

export interface DatabaseRecord {
  db_id: string;
  org_id: string;
  display_name: string;
  db_type: string;
  host: string;
  port: number;
  database_name: string;
  schema_name: string;
  provider: string;
  sync_status: string;
  is_default: boolean;
  dashboard_mode: "static" | "realtime";
  last_synced_at: string | null;
  created_at: string | null;
  is_local?: boolean;
}

export interface ListDatabasesResponse {
  success: boolean;
  databases: DatabaseRecord[];
}

export const listDatabases = (org_id: string): Promise<ListDatabasesResponse> =>
  authFetch(`${API_BASE}/api/db/list?org_id=${encodeURIComponent(org_id)}`);

export interface SyncStatusResponse {
  success: boolean;
  db_id?: string;
  status?: string;
  stage?: string;
  error?: string;
}

export const getSyncStatus = (db_id: string): Promise<SyncStatusResponse> =>
  authFetch(`${API_BASE}/api/db/sync-status?db_id=${encodeURIComponent(db_id)}`);

export const smartSync = (body: { db_id: string; org_id: string }): Promise<{ success: boolean; status?: string }> =>
  authFetch(`${API_BASE}/api/db/sync`, { method: "POST", body: JSON.stringify(body) });

export const resetDatabase = (body: { db_id: string; org_id: string }): Promise<{ success: boolean; message?: string }> =>
  authFetch(`${API_BASE}/api/db/reset`, { method: "POST", body: JSON.stringify(body) });

export const deleteDatabase = (body: { db_id: string; org_id: string }): Promise<{ success: boolean; message?: string; error?: string }> =>
  authFetch(`${API_BASE}/api/db/delete`, { method: "POST", body: JSON.stringify(body) });

export const updateDatabase = (body: { db_id: string; org_id: string; display_name: string; dashboard_mode?: "static" | "realtime" }): Promise<{ success: boolean; message?: string; error?: string }> =>
  authFetch(`${API_BASE}/api/db/update`, { method: "POST", body: JSON.stringify(body) });

export const setDefaultDatabase = (body: { db_id: string | null; org_id: string }): Promise<{ success: boolean; error?: string }> =>
  authFetch(`${API_BASE}/api/db/set-default`, { method: "POST", body: JSON.stringify(body) });

export interface UploadDatasetsResponse {
  success: boolean;
  db_id?: string;
  message?: string;
  files?: string[];
}

export async function uploadDatasets(
  files: File[],
  displayName: string,
): Promise<UploadDatasetsResponse> {
  const formData = new FormData();
  files.forEach(f => formData.append("files", f));
  formData.append("display_name", displayName);

  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/db/upload-datasets`, {
      method: "POST",
      credentials: "include",
      body: formData,
    });
  } catch (err) {
    throw new Error(err instanceof TypeError ? "Unable to reach the server." : `Request failed: ${String(err)}`);
  }

  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try { const body = await res.json(); message = body?.error || body?.message || message; } catch { /* noop */ }
    throw new Error(message);
  }

  try { return (await res.json()) as UploadDatasetsResponse; }
  catch { throw new Error("Server returned an unexpected response."); }
}

export interface DatasetRecord {
  display_name: string;
  db_type: string;
  sync_status: string;
  created_at: string | null;
  host: string;
  port: number;
  database_name: string;
  schema_name: string;
  is_local: boolean;
  dashboard_mode?: "static" | "realtime";
}

export interface ListDatasetsResponse {
  success: boolean;
  datasets: DatasetRecord[];
  message?: string;
}

export const listDatasets = (org_id: string): Promise<ListDatasetsResponse> =>
  authFetch(`${API_BASE}/api/db/list-datasets?org_id=${encodeURIComponent(org_id)}`);

export interface TableDataRequest {
  db_id: string;
  org_id: string;
  table_name: string;
}

export interface TableDataResponse {
  success: boolean;
  columns: { name: string }[];
  rows: Record<string, any>[];
  error?: string;
}

export const getTableData = (body: TableDataRequest): Promise<TableDataResponse> =>
  authFetch(`${API_BASE}/api/db/table-data`, { method: "POST", body: JSON.stringify(body) });