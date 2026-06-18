// ─── KPI Review API ───────────────────────────────────────────────────────────
import type { DashboardReviewState } from "@/lib/types";

// Backend only accepts these two values — "unreviewed" is a UI-only state
type SubmittableReviewStatus = "accepted" | "rejected";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000";

// ── GET /api/dashboard/review ─────────────────────────────────────────────────

export async function fetchReviewState(params: {
  org_id: string;
  db_id:  string;
}): Promise<DashboardReviewState> {
  const qs  = new URLSearchParams({ db_id: params.db_id });
  const res = await fetch(`${API_BASE}/api/dashboard/review?${qs}`, {
    method:      "GET",
    credentials: "include",
  });
  if (!res.ok) throw new Error(`fetchReviewState: HTTP ${res.status}`);
  const json = await res.json();
  if (!json.success) throw new Error(json.error || "Failed to load review state");
  return {
    dashboard_status: json.dashboard_status,
    confirmed_at:     json.confirmed_at ?? null,
    kpi_reviews:      json.kpi_reviews  ?? {},
  };
}

// ── POST /api/dashboard/review/kpi ────────────────────────────────────────────

export async function submitKpiReview(params: {
  db_id:           string;
  component_id:    string;
  component_title: string;
  status:          SubmittableReviewStatus;
  comment?:        string;
}): Promise<void> {
  const res = await fetch(`${API_BASE}/api/dashboard/review/kpi`, {
    method:      "POST",
    credentials: "include",
    headers:     { "Content-Type": "application/json" },
    body:        JSON.stringify(params),
  });
  if (!res.ok) throw new Error(`submitKpiReview: HTTP ${res.status}`);
  const json = await res.json();
  if (!json.success) throw new Error(json.error || "Failed to save review");
}

// ── POST /api/dashboard/review/confirm ───────────────────────────────────────

export async function confirmDashboard(params: {
  db_id: string;
}): Promise<void> {
  const res = await fetch(`${API_BASE}/api/dashboard/review/confirm`, {
    method:      "POST",
    credentials: "include",
    headers:     { "Content-Type": "application/json" },
    body:        JSON.stringify(params),
  });
  if (!res.ok) throw new Error(`confirmDashboard: HTTP ${res.status}`);
  const json = await res.json();
  if (!json.success) throw new Error(json.error || "Failed to confirm dashboard");
}

// ── DELETE /api/dashboard/review/kpi/<component_id> ──────────────────────────

export async function restoreKpi(params: {
  db_id:        string;
  component_id: string;
}): Promise<void> {
  const qs  = new URLSearchParams({ db_id: params.db_id });
  const res = await fetch(
    `${API_BASE}/api/dashboard/review/kpi/${encodeURIComponent(params.component_id)}?${qs}`,
    { method: "DELETE", credentials: "include" },
  );
  if (!res.ok) throw new Error(`restoreKpi: HTTP ${res.status}`);
  const json = await res.json();
  if (!json.success) throw new Error(json.error || "Failed to restore KPI");
}
