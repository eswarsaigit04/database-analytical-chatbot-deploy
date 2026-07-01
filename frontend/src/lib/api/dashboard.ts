// ─── Dashboard API ────────────────────────────────────────────────────────────
import type {
  DashboardComponentResult,
  DashboardComponentType,
  DashboardPeriod,
  DashboardStreamEvent,
  Granularity,
} from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000";

const SSE_HEADERS: Record<string, string> = {
  "Content-Type": "application/json",
  "Accept":       "text/event-stream",
};

async function sseStream(
  url: string,
  body: unknown,
  onEvent: (evt: DashboardStreamEvent) => void,
  signal: AbortSignal,
) {
  const res = await fetch(url, {
    method: "POST",
    headers: SSE_HEADERS,
    credentials: "include",
    body: JSON.stringify(body),
    signal,
  });

  if (!res.ok || !res.body) {
    const txt = await res.text().catch(() => "");
    onEvent({ type: "error", message: txt || `HTTP ${res.status}` });
    return;
  }

  const reader  = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buf = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    let sepIdx: number;
    while ((sepIdx = buf.indexOf("\n\n")) !== -1) {
      const raw = buf.slice(0, sepIdx);
      buf = buf.slice(sepIdx + 2);
      const dataLines = raw.split("\n").filter(l => l.startsWith("data:")).map(l => l.slice(5).trim());
      if (!dataLines.length) continue;
      try { onEvent(JSON.parse(dataLines.join("\n")) as DashboardStreamEvent); } catch { /* skip */ }
    }
  }
}

export function streamDashboard(
  params: { org_id: string; db_id: string; db_type: string; schema_name: string; force_refresh?: boolean },
  onEvent: (evt: DashboardStreamEvent) => void,
): AbortController {
  const controller = new AbortController();
  (async () => {
    try { await sseStream(`${API_BASE}/api/dashboard/generate`, params, onEvent, controller.signal); }
    catch (err: unknown) { if (err instanceof Error && err.name !== "AbortError") onEvent({ type: "error", message: String(err) }); }
  })();
  return controller;
}

export function refreshDashboard(
  params: { org_id: string; db_id: string; db_type: string; schema_name: string },
  onEvent: (evt: DashboardStreamEvent) => void,
): AbortController {
  return streamDashboard({ ...params, force_refresh: true }, onEvent);
}

export function filterDashboard(
  params: { org_id: string; db_id: string; db_type: string; period: DashboardPeriod },
  onEvent: (evt: DashboardStreamEvent) => void,
): AbortController {
  const controller = new AbortController();
  (async () => {
    try { await sseStream(`${API_BASE}/api/dashboard/filter`, params, onEvent, controller.signal); }
    catch (err: unknown) { if (err instanceof Error && err.name !== "AbortError") onEvent({ type: "error", message: String(err) }); }
  })();
  return controller;
}

export function rebucketDashboard(
  params: { org_id: string; db_id: string; db_type: string; schema_name: string; granularity: Granularity; period?: DashboardPeriod; comp_ids?: string[] },
  onEvent: (evt: DashboardStreamEvent) => void,
): AbortController {
  const controller = new AbortController();
  (async () => {
    try { await sseStream(`${API_BASE}/api/dashboard/rebucket`, params, onEvent, controller.signal); }
    catch (err: unknown) { if (err instanceof Error && err.name !== "AbortError") onEvent({ type: "error", message: String(err) }); }
  })();
  return controller;
}

export async function filterCategories(params: {
  org_id: string; db_id: string; db_type: string; schema_name: string;
  comp_id: string; filter_values: string[] | null; period?: DashboardPeriod;
}): Promise<import("@/lib/types").DashboardComponentResult | null> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/filter-categories`, {
      method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) return null;
    const json = await res.json();
    return json.success ? json.component : null;
  } catch { return null; }
}

export async function filterBins(params: {
  org_id: string; db_id: string; db_type: string; schema_name: string;
  comp_id: string; bins: number; period?: DashboardPeriod;
}): Promise<import("@/lib/types").DashboardComponentResult | null> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/filter-bins`, {
      method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) return null;
    const json = await res.json();
    return json.success ? json.component : null;
  } catch { return null; }
}

export function liveRefreshDashboard(
  params: { org_id: string; db_id: string; db_type: string; schema_name: string },
  onEvent: (evt: DashboardStreamEvent) => void,
): AbortController {
  const controller = new AbortController();
  (async () => {
    try { await sseStream(`${API_BASE}/api/dashboard/live-refresh`, params, onEvent, controller.signal); }
    catch (err: unknown) { if (err instanceof Error && err.name !== "AbortError") onEvent({ type: "error", message: String(err) }); }
  })();
  return controller;
}

export async function saveDashboardLayout(
  params: {
    db_id: string;
    components: DashboardComponentResult[];
    title?: string;
  }
): Promise<{ success: boolean; message?: string }> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/save_layout`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
      credentials: "include",
    });
    if (!res.ok) {
      const json = await res.json().catch(() => ({}));
      return { success: false, message: json.message || "Failed to save layout" };
    }
    return await res.json();
  } catch (err) {
    return { success: false, message: String(err) };
  }
}


export interface DashboardStatusResponse {
  success: boolean;
  cached: boolean;
  generated_at?: string;
  age_minutes?: number;
}

export async function getDashboardStatus(org_id: string, db_id: string): Promise<DashboardStatusResponse> {
  try {
    const res = await fetch(
      `${API_BASE}/api/dashboard/status?org_id=${encodeURIComponent(org_id)}&db_id=${encodeURIComponent(db_id)}`,
      { credentials: "include" },
    );
    if (!res.ok) return { success: false, cached: false };
    const json = await res.json();
    return {
      success:      Boolean(json.success),
      cached:       Boolean(json.cached),
      generated_at: typeof json.generated_at === "string" ? json.generated_at : undefined,
      age_minutes:  typeof json.age_minutes  === "number" ? json.age_minutes  : undefined,
    };
  } catch {
    return { success: false, cached: false };
  }
}


export async function previewChart(
  params: {
    db_id: string;
    db_type: string;
    schema_name: string;
    component: DashboardComponentResult;
    type: DashboardComponentType;
  }
): Promise<{ success: boolean; component?: DashboardComponentResult; message?: string }> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/preview_chart`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) return { success: false, message: `HTTP ${res.status}` };
    return res.json();
  } catch (err) {
    return { success: false, message: String(err) };
  }
}

export async function updateDashboardComponent(
  params: {
    db_id: string;
    db_type: string;
    schema_name: string;
    component_id: string;
    type: DashboardComponentType;
  }
): Promise<{ success: boolean; component?: DashboardComponentResult; message?: string }> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/update_component`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) return { success: false, message: `HTTP ${res.status}` };
    return res.json();
  } catch (err) {
    return { success: false, message: String(err) };
  }
}

export async function generateCustomWidget(
  params: {
    db_id: string;
    db_type: string;
    schema_name: string;
    prompt: string;
    org_id?: string;
  }
): Promise<{ success: boolean; widget?: { sql: string; type: DashboardComponentType; title: string }; message?: string }> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/ai-widget`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) return { success: false, message: `HTTP ${res.status}` };
    return res.json();
  } catch (err) {
    return { success: false, message: String(err) };
  }
}

export interface EligibleColumnsResponse {
  success: boolean;
  x_axis_eligible?: string[];
  y_axis_eligible?: string[];
  kpi_value_eligible?: string[];
  table_eligible?: string[];
  donut_eligible?: string[];
  line_x_eligible?: string[];
  line_y_eligible?: string[];
  bar_x_eligible?: string[];
  bar_y_eligible?: string[];
  donut_value_eligible?: string[];
  table_agg_numeric_eligible?: string[];
  table_agg_categorical_eligible?: string[];
  message?: string;
}

export async function fetchEligibleColumns(params: {
  db_id: string;
  db_type: string;
  schema_name: string;
  table_name: string;
  org_id?: string;
  widget_type?: DashboardComponentType;
}): Promise<EligibleColumnsResponse> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/eligible-columns`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) return { success: false, message: `HTTP ${res.status}` };
    return res.json();
  } catch (err) {
    return { success: false, message: String(err) };
  }
}

export interface ShortlistedChart {
  widget_type: DashboardComponentType;
  title: string;
  x_col?: string;
  y_col?: string;
  y_cols?: string[];
  val_col?: string;
  join_info?: any;
}

export interface ShortlistChartsResponse {
  success: boolean;
  charts?: ShortlistedChart[];
  message?: string;
}

export async function shortlistCharts(params: {
  db_id: string;
  db_type: string;
  schema_name: string;
  table_name: string;
  selected_columns: any[];
  org_id?: string;
}): Promise<ShortlistChartsResponse> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/shortlist-charts`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) return { success: false, message: `HTTP ${res.status}` };
    return res.json();
  } catch (err) {
    return { success: false, message: String(err) };
  }
}


/** Sends user's UI selections to backend: LLM writes SQL → _execute_component renders it. */
export async function buildWidget(params: {
  db_id: string;
  db_type: string;
  schema_name: string;
  widget_type: DashboardComponentType;
  table_name: string;
  x_col: string;
  y_col: string;
  y_cols?: string[];
  y_cols_config?: { column: string; agg: string }[];
  agg: string;
  icon?: string;
  interval?: string | number;
  join_info?: any;
}): Promise<{ success: boolean; component?: DashboardComponentResult; message?: string }> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/build-widget`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) return { success: false, message: `HTTP ${res.status}` };
    return res.json();
  } catch (err) {
    return { success: false, message: String(err) };
  }
}

export interface TableCondition {
  columnName: string;
  operator: string;
  value: string;
  valueMin?: string;
  valueMax?: string;
  type: string;
  isRange: boolean;
}

export async function buildCustomTable(params: {
  db_id: string;
  db_type: string;
  schema_name: string;
  table_name: string;
  columns: string[];
  conditions: TableCondition[];
  agg_mode?: boolean;
  agg_col?: string;
  agg_func?: string;
  agg_col_is_categorical?: boolean;
  join_info?: any;
}): Promise<{ success: boolean; component?: DashboardComponentResult; message?: string }> {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/build-custom-table`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    });
    if (!res.ok) return { success: false, message: `HTTP ${res.status}` };
    return res.json();
  } catch (err) {
    return { success: false, message: String(err) };
  }
}
