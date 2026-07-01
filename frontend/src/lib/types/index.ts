// ─── Shared DB-related TypeScript types ───────────────────────────────────────
// Centralised type definitions for the Database Analytics app.

export interface AuthUser {
  user_id: string;
  name: string;
  email: string;
  org_id: string;
  org_name: string;
}

export interface AuthResponse {
  success: boolean;
  token?: string;
  user?: AuthUser;
  message?: string;
}

// ── Chat / Query ─────────────────────────────────────────────────────────────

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
  visualizations?: string[];
  conversation_id?: string;
  message?: string;
  user_message_id?: string;
  assistant_message_id?: string;
}

export type StreamEvent =
  | { type: "open" }
  | { type: "progress"; step: string; label: string; status: "start" | "done" | "retry";[k: string]: unknown }
  | { type: "final"; result: QueryResponse & Record<string, unknown> }
  | { type: "error"; message: string }
  | { type: "done" };

// ── Schema ──────────────────────────────────────────────────────────────────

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

export interface InspectSchemaResponse {
  success: boolean;
  tables: { table_name: string; org_id: string; db_id: string; table_details: Record<string, unknown> }[];
  count: number;
}

// ── Database Management ──────────────────────────────────────────────────────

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

export interface GetSchemasResponse {
  success: boolean;
  schemas: string[];
}

export interface RegisterDBRequest extends DBCredentials {
  org_id: string;
  display_name: string;
  schema_name?: string;
}

export interface RegisterDBResponse {
  success: boolean;
  db_id?: string;
  status?: string;
  error?: string;
}

export interface DatabaseRecord {
  db_id: string;
  org_id: string;
  display_name: string;
  db_type: string;
  host: string;
  port: number;
  database_name: string;
  schema_name: string;
  sync_status: string;
  is_default?: boolean;
  dashboard_mode?: "static" | "realtime";
  last_synced_at: string | null;
  created_at: string | null;
}

export interface ListDatabasesResponse {
  success: boolean;
  databases: DatabaseRecord[];
}

export interface SyncStatusResponse {
  success: boolean;
  db_id?: string;
  status?: string;
  stage?: string;
  error?: string;
}

// ── Chat History ─────────────────────────────────────────────────────────────

export interface ChatConversation {
  conversation_id: string;
  org_id: string;
  user_id: string;
  db_id: string | null;
  title: string;
  created_at: string | null;
  updated_at: string | null;
  message_count?: number;
}

export interface ChatMessageRecord {
  message_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  sql?: string | null;
  query_type?: string | null;
  understanding?: string | Record<string, any> | null;
  data?: Record<string, unknown>[] | null;
  charts?: string[] | null;
  is_error: boolean;
  created_at: string | null;
}

export interface ListChatsResponse {
  success: boolean;
  conversations: ChatConversation[];
}

export interface GetChatResponse {
  success: boolean;
  conversation: ChatConversation;
  messages: ChatMessageRecord[];
}

// ── AI-Generated Dashboard ───────────────────────────────────────────────────

export type DashboardComponentType =
  | "kpi_card"
  | "line_chart"
  | "bar_chart"
  | "donut_chart"
  | "pie_chart"
  | "scatter_chart"
  | "histogram"
  | "data_table"
  | "multi_line_chart";

export type DashboardComponentSize = "small" | "medium" | "large";

export interface DashboardComponentResult {
  id: string;
  type: DashboardComponentType;
  title: string;
  size: DashboardComponentSize;
  // kpi_card
  kpi_value?: number | string | null;
  kpi_format?: "number" | "currency" | "percent" | "decimal";
  icon?: string;
  // line_chart | bar_chart | donut_chart
  plotly_html?: string;
  // data_table
  table_data?: Record<string, unknown>[];
  table_columns?: string[];
  // error state
  error?: string | null;
  // Chart axis labels — set by LLM, used by chart renderer for human-readable titles
  x_label?: string | null;
  y_label?: string | null;
  // Internal fields — stored by backend for filter/rebucket re-execution (not rendered)
  _sql?: string;
  _icon?: string | null;
  _x_key?: string | null;
  _y_key?: string | null;
  _label_key?: string | null;
  _value_key?: string | null;
  _format?: string | null;
  _time_column?: string | null;
  _x_label?: string | null;
  _y_label?: string | null;
  // LLM-decided filter config — persisted through all re-executions
  filter?: ComponentFilter;
}

export interface DashboardTokenUsage {
  input_tokens:  number;
  output_tokens: number;
  total_tokens:  number;
  model:         string;
}

export type DashboardPeriod = "all" | "1m" | "1y";
export type Granularity = "day" | "week" | "month" | "quarter" | "year";

/** LLM-decided filter config — one per non-kpi_card component */
export interface ComponentFilter {
  type: "granularity" | "top_n" | "category" | "bins" | "search" | "none";
  // granularity
  default_granularity?: Granularity;
  // top_n
  default_n?: number;
  metric_key?: string;
  // bins
  default_bins?: number;
  /**
   * LLM-decided option list for the filter dropdown.
   * granularity → Granularity[]  e.g. ["week","month","quarter"]
   * top_n       → number[]       e.g. [5,10,20]  (-1 = "All")
   * bins        → number[]       e.g. [10,20,50]
   * Absent = frontend falls back to its own defaults.
   */
  options?: string[] | number[];
}

/** Mutable filter state stored per component in DynamicDashboard */
export interface ChartFilterState {
  granularity?:        Granularity;
  selectedCategories?: Set<string> | null; // null = all selected
  topN?:               number;
  bins?:               number;
}

export type DashboardStreamEvent =
  | { type: "open" }
  | { type: "component"; component: DashboardComponentResult }
  | { type: "done"; title: string; cached: boolean; token_usage?: DashboardTokenUsage }
  | { type: "error"; message: string };

// ── KPI Review ───────────────────────────────────────────────────────────────

export type KpiReviewStatus = "unreviewed" | "accepted" | "rejected";
export type DashboardReviewStatus = "review_pending" | "confirmed";

export interface KpiReview {
  component_id:    string;
  component_title: string;
  status:          KpiReviewStatus;
  comment:         string | null;
  reviewed_at:     string | null;
}

export interface DashboardReviewState {
  dashboard_status: DashboardReviewStatus;
  confirmed_at:     string | null;
  kpi_reviews:      Record<string, KpiReview>;
}

// ── Org Settings ─────────────────────────────────────────────────────────────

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
