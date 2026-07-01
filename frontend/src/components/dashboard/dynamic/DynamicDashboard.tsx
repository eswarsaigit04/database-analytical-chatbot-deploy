"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, RefreshCw, Sparkles, AlertCircle, X, Settings, CheckCircle } from "lucide-react";
import type { DatabaseRecord } from "@/lib/api";

import type {
  DashboardComponentResult,
  DashboardStreamEvent,
  DashboardTokenUsage,
  DashboardReviewState,
  KpiReviewStatus,
} from "@/lib/types";
import {
  streamDashboard,
  refreshDashboard,
  liveRefreshDashboard,
  saveDashboardLayout,
} from "@/lib/api";
import { fetchReviewState, submitKpiReview, confirmDashboard, restoreKpi } from "@/lib/api/review";
import { useDashboardState } from "@/context/DashboardStateContext";
import { KpiCard }           from "./KpiCard";
import { KpiSelector }       from "./KpiSelector";
import { DynamicChart }      from "./DynamicChart";
import { DynamicDataTable }  from "./DynamicDataTable";
import { CustomizeKpiModal } from "../customizekpi";
import { ChartFilterPanel, type ChartFilter } from "./ChartFilterPanel";
import { ToastContainer, useToast } from "@/components/ui";

// ─── Types ───────────────────────────────────────────────────────────────────

interface DynamicDashboardProps {
  orgId:                string;
  dbId:                 string;
  dbType:               string;
  schemaName:           string;
  dbName:               string;
  userId?:              string;
  reviewMode?:          boolean;
  dashboardMode?:       "static" | "realtime";
  allDatabases?:        DatabaseRecord[];
  selectedDb?:          DatabaseRecord | null;
  onDbChange?:          (db: DatabaseRecord) => void;
  onReviewConfirmed?:   () => void;
  onToggleReviewMode?:  () => void;
}

// ─── DbSwitcher ───────────────────────────────────────────────────────────────

const DB_TYPE_LABEL: Record<string, string> = {
  postgresql: "PG", mysql: "MY", sqlite: "SQ", oracle: "ORA", oracledb: "ORA",
};

function DbSwitcher({
  title,
  databases,
  selected,
  onChange,
}: {
  title:     string;
  databases: DatabaseRecord[];
  selected:  DatabaseRecord | null | undefined;
  onChange:  (db: DatabaseRecord) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const hasManyDbs = databases.length > 1;

  useEffect(() => {
    if (!open) return;
    function onOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, [open]);

  const dbLabel = (db: DatabaseRecord) =>
    DB_TYPE_LABEL[db.db_type.toLowerCase()] ?? db.db_type.slice(0, 3).toUpperCase();

  const isSynced = (db: DatabaseRecord) =>
    db.sync_status === "synced" || db.sync_status === "completed";

  return (
    <div ref={ref} style={{ position: "relative" }}>
      {/* Title trigger — looks like the original bold text, gains chevron when >1 DB */}
      <button
        onClick={() => hasManyDbs && setOpen(o => !o)}
        style={{
          display: "flex", alignItems: "center", gap: 5,
          background: "none", border: "none", padding: "2px 4px",
          borderRadius: 6, cursor: hasManyDbs ? "pointer" : "default",
          color: "var(--foreground)",
        }}
      >
        <span style={{ fontSize: "0.82rem", fontWeight: 700 }}>
          {title}
        </span>
        {hasManyDbs && (
          <ChevronDown
            size={13}
            color="var(--muted)"
            style={{ transition: "transform 0.18s", transform: open ? "rotate(180deg)" : "none" }}
          />
        )}
      </button>

      {/* Dropdown list */}
      {open && hasManyDbs && (
        <div style={{
          position: "absolute", top: "calc(100% + 6px)", left: 0, zIndex: 300,
          background: "var(--card-bg, #ffffff)", border: "1px solid var(--card-border)",
          borderRadius: 10, boxShadow: "0 8px 28px rgba(0,0,0,0.13)",
          minWidth: 240, overflow: "hidden", padding: "4px 0",
        }}>
          {databases.map(db => {
            const synced     = isSynced(db);
            const isSelected = db.db_id === selected?.db_id;
            return (
              <button
                key={db.db_id}
                disabled={!synced}
                onClick={() => { onChange(db); setOpen(false); }}
                style={{
                  width: "100%", textAlign: "left", padding: "8px 12px",
                  display: "flex", alignItems: "center", gap: 10,
                  background: isSelected ? "var(--primary-bg)" : "transparent",
                  border: "none", cursor: synced ? "pointer" : "not-allowed",
                  opacity: synced ? 1 : 0.45, color: "var(--foreground)",
                }}
                onMouseEnter={e => {
                  if (synced && !isSelected)
                    (e.currentTarget as HTMLButtonElement).style.background = "var(--bg)";
                }}
                onMouseLeave={e => {
                  (e.currentTarget as HTMLButtonElement).style.background =
                    isSelected ? "var(--primary-bg)" : "transparent";
                }}
              >
                <span style={{
                  fontSize: "0.6rem", fontWeight: 700, padding: "2px 5px",
                  borderRadius: 4, flexShrink: 0,
                  background: isSelected ? "var(--primary)" : "var(--card-border)",
                  color: isSelected ? "#fff" : "var(--muted)",
                }}>
                  {dbLabel(db)}
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: "0.8rem", fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                    {db.display_name}
                  </div>
                  <div style={{ fontSize: "0.68rem", color: "var(--muted)", marginTop: 1 }}>
                    {synced ? db.db_type : db.sync_status}
                  </div>
                </div>
                <span style={{
                  width: 7, height: 7, borderRadius: "50%", flexShrink: 0,
                  background: synced ? "var(--success)" : "var(--warning, #f59e0b)",
                }} />
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ─── GeneratingOverlay ────────────────────────────────────────────────────────

const GENERATING_STEPS = [
  { label: "Loading",   sub: "Reading your database schema" },
  { label: "Creating",  sub: "Planning KPIs and chart types" },
  { label: "Drafting",  sub: "Writing queries for each component" },
  { label: "Building",  sub: "Executing and rendering results" },
];

function GeneratingOverlay() {
  const [step, setStep] = useState(0);

  useEffect(() => {
    const t = setInterval(() => setStep(s => (s + 1) % GENERATING_STEPS.length), 2000);
    return () => clearInterval(t);
  }, []);

  const current = GENERATING_STEPS[step];

  return (
    <div style={{
      display: "flex", flexDirection: "column", alignItems: "center",
      justifyContent: "center", gap: 24, padding: "80px 32px", minHeight: 320,
    }}>
      {/* Pulsing icon */}
      <div style={{
        width: 56, height: 56, borderRadius: 18,
        background: "var(--primary-bg)",
        display: "flex", alignItems: "center", justifyContent: "center",
        animation: "genPulse 2s ease-in-out infinite",
      }}>
        <Sparkles size={26} color="var(--primary)" />
      </div>

      {/* Label — key forces remount so fade-in retriggers on each step */}
      <div style={{ textAlign: "center", minHeight: 52 }}>
        <p
          key={step}
          style={{
            fontSize: "1.1rem", fontWeight: 800, color: "var(--foreground)",
            margin: "0 0 6px", animation: "genFade 0.35s ease-out both",
          }}
        >
          {current.label}
        </p>
        <p
          key={`sub-${step}`}
          style={{
            fontSize: "0.78rem", color: "var(--muted)", margin: 0,
            animation: "genFade 0.35s ease-out 0.06s both",
          }}
        >
          {current.sub}
        </p>
      </div>

      {/* Step progress dots */}
      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
        {GENERATING_STEPS.map((_, i) => (
          <span
            key={i}
            style={{
              height: 6, borderRadius: 3,
              width: i === step ? 20 : 6,
              background: i === step ? "var(--primary)" : "var(--card-border)",
              transition: "all 0.35s ease",
            }}
          />
        ))}
      </div>
    </div>
  );
}

const LIVE_REFRESH_INTERVAL_MS = 30_000;

interface CompFilterState {
  filteredHtml: string | null;
  filteredRows: Record<string, unknown>[] | null;
  activeFilter: ChartFilter;
}

// ─── Constants ───────────────────────────────────────────────────────────────

const SPAN: Record<string, number> = { small: 1, medium: 2, large: 4 };

const FILTERABLE_TYPES = new Set(["bar_chart", "line_chart", "pie_chart", "donut_chart", "histogram", "scatter_chart", "multi_line_chart"]);

function componentHasData(comp: DashboardComponentResult): boolean {
  if (comp.error) return false;
  if (comp.type === "kpi_card")   return comp.kpi_value !== null && comp.kpi_value !== undefined && comp.kpi_value !== "";
  if (comp.type === "data_table") return Array.isArray(comp.table_data) && comp.table_data.length > 0;
  // charts: ok if plotly html present and valid, or table_data fallback exists
  if (comp.plotly_html) {
    return !hasInvalidChartData(comp.plotly_html, comp.type);
  }
  return Array.isArray(comp.table_data) && comp.table_data.length > 0;
}
const EMPTY_FILTER: ChartFilter = {
  yMin: "", yMax: "", selectedCategories: [],
  xMode: "intervals", selectedIntervals: [], xMin: "", xMax: "", categoryColors: {},
};

// ─── Helpers ─────────────────────────────────────────────────────────────────

function toFriendlyError(raw?: string | null): string {
  if (!raw) return "Data temporarily unavailable";
  const r = raw.toLowerCase();
  if (r.includes("no data") || r.includes("empty"))               return "No data available";
  if (r.includes("chart generation") || r.includes("plotly"))     return "Chart could not be rendered";
  if (r.includes("no sql") || r.includes("no sql provided"))      return "Data temporarily unavailable";
  if (r.includes("no schema") || r.includes("schema sync"))       return "Database not synced — please run a schema sync";
  if (r.includes("no cached") || r.includes("generate first"))    return "Dashboard not generated yet — click Refresh";
  if (r.includes("column") || r.includes("alias"))                return "Data format mismatch — try refreshing";
  if (r.includes("connection") || r.includes("timeout"))          return "Connection issue — please try again";
  if (r.startsWith("ai could not"))                               return "Could not generate dashboard for this schema";
  return "Something went wrong — try refreshing";
}

function extractPlotlyRows(
  html: string,
  xKey: string,
  yKey: string,
): Record<string, unknown>[] {
  try {
    const dataMatch = html.match(/Plotly\.[a-zA-Z]+\([^,]+,\s*(\[[\s\S]*\])\s*,\s*\{/);
    if (!dataMatch) return [];
    const traces: unknown[] = JSON.parse(dataMatch[1]);
    if (!Array.isArray(traces) || !traces.length) return [];
    const trace = traces[0] as Record<string, unknown[]>;
    const xs: unknown[] = (trace.x ?? trace.labels ?? []) as unknown[];
    const ys: unknown[] = (trace.y ?? trace.values ?? []) as unknown[];
    const rows: Record<string, unknown>[] = [];
    const len = Math.max(xs.length, ys.length);
    for (let i = 0; i < len; i++) {
      rows.push({ [xKey]: xs[i] ?? null, [yKey]: ys[i] ?? null });
    }
    return rows;
  } catch {
    return [];
  }
}

function buildFilteredHtml(
  originalHtml: string,
  rows: Record<string, unknown>[],
  xKey: string,
  yKey: string,
  chartType: string,
  filter?: ChartFilter,
): string {
  const parseIfNumeric = (v: unknown) => {
    if (typeof v === "string" && v.trim() !== "") {
      const n = Number(v); if (!isNaN(n)) return n;
    }
    return v;
  };
  const xs = rows.map(r => parseIfNumeric(r[xKey]));
  const ys = rows.map(r => parseIfNumeric(r[yKey]));
  const DEFAULTS = ["#1f77b4","#ff7f0e","#2ca02c","#d62728","#9467bd","#8c564b","#e377c2","#7f7f7f","#bcbd22","#17becf"];

  let traceJson: string;
  if (chartType === "pie_chart" || chartType === "donut_chart") {
    const hole = chartType === "donut_chart" ? 0.45 : 0;
    const hasColors = filter?.categoryColors && Object.keys(filter.categoryColors).length > 0;
    const colors = hasColors ? xs.map((c, i) => filter!.categoryColors![String(c)] || DEFAULTS[i % DEFAULTS.length]) : undefined;
    traceJson = JSON.stringify([{ type: "pie", labels: xs, values: ys, hole, ...(colors ? { marker: { colors } } : {}) }]);
  } else if (chartType === "scatter_chart") {
    traceJson = JSON.stringify([{ type: "scatter", mode: "markers", x: xs, y: ys, marker: { color: "#6366f1", size: 8 } }]);
  } else if (chartType === "line_chart") {
    traceJson = JSON.stringify([{ type: "scatter", mode: "lines+markers", x: xs, y: ys, line: { color: "#6366f1", width: 2.5 } }]);
  } else if (chartType === "histogram") {
    traceJson = JSON.stringify([{ type: "histogram", x: xs, marker: { color: "#6366f1" }, nbinsx: 30 }]);
  } else {
    const hasColors = filter?.categoryColors && Object.keys(filter.categoryColors).length > 0;
    const color = hasColors ? xs.map(c => filter!.categoryColors![String(c)] || "#6366f1") : "#6366f1";
    traceJson = JSON.stringify([{ type: "bar", x: xs, y: ys, marker: { color } }]);
  }

  let html = originalHtml.replace(/(Plotly\.[a-zA-Z]+\([^,]+,\s*)\[[\s\S]*\](\s*,\s*\{)/, `$1${traceJson}$2`);

  const hasY = filter && (filter.yMin !== "" || filter.yMax !== "") && chartType !== "pie_chart" && chartType !== "donut_chart";
  const hasX = filter && chartType === "scatter_chart" && ((filter.xMin ?? "") !== "" || (filter.xMax ?? "") !== "");
  if (hasY || hasX) {
    const yMin = hasY && filter.yMin !== "" ? filter.yMin : "null";
    const yMax = hasY && filter.yMax !== "" ? filter.yMax : "null";
    const xMin = hasX && (filter.xMin ?? "") !== "" ? filter.xMin : "null";
    const xMax = hasX && (filter.xMax ?? "") !== "" ? filter.xMax : "null";
    html += `<script>(function r(){var g=document.querySelector('.plotly-graph-div');if(g&&window.Plotly&&g._fullLayout){var u={};if(${hasY}){u['yaxis.range']=[${yMin}!==null?${yMin}:(g._fullLayout.yaxis.range||[0,10])[0],${yMax}!==null?${yMax}:(g._fullLayout.yaxis.range||[0,10])[1]];u['yaxis.autorange']=false;}if(${hasX}){u['xaxis.range']=[${xMin}!==null?${xMin}:(g._fullLayout.xaxis.range||[0,10])[0],${xMax}!==null?${xMax}:(g._fullLayout.xaxis.range||[0,10])[1]];u['xaxis.autorange']=false;}window.Plotly.relayout(g,u);}else{setTimeout(r,50);}})();</script>`;
  }
  return html || originalHtml;
}

// Frontend safety-net: detects visually broken charts from Plotly HTML alone.
// The backend's _validate_chart_data catches these at generation time, but
// cached or live-refreshed components may have been generated before that fix.
//
// Checks (all generic, not specific to any domain):
//   1. Empty trace array — "x":[] or "y":[]
//   2. Single data point on a line chart — can't draw a line
//   3. X-axis timestamps collapsed to < 1 day — raw datetime column, not bucketed
//   4. Y-axis values are all ISO datetimes — SQL returned interval/timedelta type
function hasInvalidChartData(html: string, chartType: string): boolean {
  if (["donut_chart", "pie_chart", "sunburst_chart", "map_chart"].includes(chartType)) {
    return false;
  }
  try {
    // Match "x": or "y": followed by a FLAT array (no nested brackets).
    // This skips layout colorscale/colorway arrays which ARE nested.
    function extractAxis(key: "x" | "y"): unknown[] | null {
      const re = new RegExp(`"${key}":\\s*(\\[[^\\[\\]]*\\])`);
      const m = html.match(re);
      if (!m) return null;
      try { return JSON.parse(m[1]); } catch { return null; }
    }

    function allAreTimestamps(arr: unknown[]): boolean {
      if (arr.length < 2) return false;
      return arr.every(v => v !== null && !isNaN(Date.parse(String(v))));
    }

    const xs = extractAxis("x");
    const ys = extractAxis("y");

    // 1. Empty arrays — chart has no data to render
    if (xs && xs.length === 0) return true;
    if (ys && ys.length === 0) return true;

    // 2. Single point on a line chart — cannot draw a line
    if (chartType === "line_chart" && xs && xs.length === 1) return true;

    // 3. X-axis: all timestamps within one day (non-bucketed datetime column)
    if (xs && allAreTimestamps(xs)) {
      const ts = xs.map(v => Date.parse(String(v)));
      if (Math.max(...ts) - Math.min(...ts) < 86_400_000) return true;
    }

    // 4. Y-axis: all values are ISO datetimes (interval serialised as datetime)
    if (ys && allAreTimestamps(ys)) return true;

    return false;
  } catch {
    return false;
  }
}

function injectTheme(html: string): string {
  const style = `<style>html,body{margin:0;padding:0;background:transparent !important;overflow:hidden;width:100%;height:100%}.plotly-graph-div{width:100% !important;height:100vh !important}</style>`;
  if (html.includes("</head>")) return html.replace("</head>", `${style}</head>`);
  return style + html;
}

function getRawRows(
  comp: DashboardComponentResult,
  xKey: string,
  yKey: string,
): Record<string, unknown>[] {
  if ((comp as any).raw_data?.length) return (comp as any).raw_data;
  if (!comp.plotly_html) return [];
  if (comp.type !== "histogram" && (!xKey || !yKey)) return [];
  return extractPlotlyRows(comp.plotly_html, xKey, yKey);
}

// ─── ExpandedChartModal ───────────────────────────────────────────────────────

function ExpandedChartModal({
  comp,
  filterState,
  onClose,
  onFilterApplied,
}: {
  comp: DashboardComponentResult;
  filterState: CompFilterState;
  onClose: () => void;
  onFilterApplied: (compId: string, filter: ChartFilter, filteredRows: Record<string, unknown>[]) => void;
}) {
  const xKey = comp._x_key ?? comp._label_key ?? (comp as any).x_key ?? (comp as any).label_key ?? "";
  const yKey = comp._y_key ?? comp._value_key ?? (comp as any).y_key ?? (comp as any).value_key ?? "";
  const rawRows = getRawRows(comp, xKey, yKey);
  const isFilterable = FILTERABLE_TYPES.has(comp.type) && rawRows.length > 0;

  // Local modal filter state — starts from current global state for this comp
  const [modalFilter, setModalFilter] = useState<ChartFilter>(filterState.activeFilter ?? EMPTY_FILTER);
  const [modalHtml,   setModalHtml]   = useState<string | null>(filterState.filteredHtml ?? null);

  // X categories from raw data
  const xCategories: string[] = (() => {
    if (!xKey && comp.type !== "histogram") return [];
    const seen = new Set<string>();
    rawRows.forEach(r => {
      const v = r[xKey];
      if (v !== null && v !== undefined) seen.add(String(v));
    });
    return Array.from(seen);
  })();

  const applyModalFilter = (filter: ChartFilter) => {
    setModalFilter(filter);
    let filtered = [...rawRows];

    if (comp.type === "histogram") {
      if (filter.xMode === "custom") {
        const min = filter.xMin !== "" ? parseFloat(filter.xMin) : -Infinity;
        const max = filter.xMax !== "" ? parseFloat(filter.xMax) :  Infinity;
        filtered = filtered.filter(r => { const v = parseFloat(String(r[xKey])); return !isNaN(v) && v >= min && v <= max; });
      } else if ((filter.selectedIntervals ?? []).length > 0) {
        filtered = filtered.filter(r => {
          const v = parseFloat(String(r[xKey]));
          if (isNaN(v)) return false;
          return filter.selectedIntervals!.some(iv => { const p = iv.split(" - "); return p.length === 2 && v >= parseFloat(p[0]) && v <= parseFloat(p[1]); });
        });
      }
    } else {
      if (filter.selectedCategories.length > 0 && xKey) {
        const catSet = new Set(filter.selectedCategories);
        filtered = filtered.filter(r => catSet.has(String(r[xKey])));
      }
    }
    const ct = comp.type as string;
    if ((filter.yMin !== "" || filter.yMax !== "") && yKey && ct !== "pie_chart" && ct !== "donut_chart") {
      const min = filter.yMin !== "" ? parseFloat(filter.yMin) : -Infinity;
      const max = filter.yMax !== "" ? parseFloat(filter.yMax) :  Infinity;
      filtered = filtered.filter(r => { const v = parseFloat(String(r[yKey])); return !isNaN(v) && v >= min && v <= max; });
    }

    const html = comp.plotly_html
      ? buildFilteredHtml(comp.plotly_html, filtered, xKey, yKey, comp.type, filter)
      : null;
    setModalHtml(html);
    onFilterApplied(comp.id, filter, filtered);
  };

  const resetModalFilter = () => {
    setModalFilter(EMPTY_FILTER);
    setModalHtml(null);
    onFilterApplied(comp.id, EMPTY_FILTER, rawRows);
  };

  const displayHtml = modalHtml ?? comp.plotly_html;

  return (
    <div
      onClick={onClose}
      style={{
        position: "fixed", top: 0, left: 0, right: 0, bottom: 0,
        background: "rgba(15,23,42,0.55)",
        backdropFilter: "blur(6px)",
        display: "flex", alignItems: "center", justifyContent: "center",
        zIndex: 1000,
        animation: "fadeIn 0.2s ease-out",
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: "var(--card-bg, #ffffff)",
          border: "1px solid rgba(0,0,0,0.08)",
          borderRadius: 18,
          boxShadow: "0 24px 64px -8px rgba(0,0,0,0.22), 0 8px 24px -4px rgba(0,0,0,0.08)",
          width: "92%",
          maxWidth: 1100,
          height: "84vh",
          display: "flex",
          flexDirection: "column",
          overflow: "hidden",
          animation: "modalSlideIn 0.28s cubic-bezier(0.16,1,0.3,1)",
        }}
      >
        {/* ── Modal header ── */}
        <div style={{
          padding: "13px 20px",
          borderBottom: "1px solid rgba(0,0,0,0.06)",
          display: "flex", justifyContent: "space-between", alignItems: "center",
          flexShrink: 0,
          background: "var(--card-bg, #ffffff)",
        }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span style={{ fontSize: "0.88rem", fontWeight: 700, color: "var(--foreground)" }}>
              {comp.title}
            </span>
            {/* Active filter badge */}
            {(modalFilter.yMin !== "" || modalFilter.yMax !== "" || modalFilter.selectedCategories.length > 0) && (
              <span style={{
                fontSize: "0.62rem", fontWeight: 700,
                color: "var(--primary)",
                background: "var(--primary-bg, rgba(99,102,241,0.08))",
                padding: "2px 8px", borderRadius: 99,
                border: "1px solid rgba(99,102,241,0.2)",
              }}>
                Filtered
              </span>
            )}
          </div>
          <button
            onClick={onClose}
            style={{
              background: "rgba(0,0,0,0.05)", border: "none", borderRadius: "50%",
              width: 30, height: 30, cursor: "pointer",
              display: "flex", alignItems: "center", justifyContent: "center",
              color: "var(--muted)", transition: "background 0.15s",
            }}
            onMouseEnter={e => (e.currentTarget.style.background = "rgba(0,0,0,0.1)")}
            onMouseLeave={e => (e.currentTarget.style.background = "rgba(0,0,0,0.05)")}
          >
            <X size={15} />
          </button>
        </div>

        {/* ── Modal body: filter panel (left) + chart (right) ── */}
        <div style={{ flex: 1, display: "flex", overflow: "hidden", minHeight: 0 }}>

          {/* Left filter panel — always visible for filterable chart types */}
          {isFilterable && (
            <div style={{
              width: 240,
              flexShrink: 0,
              borderRight: "1.5px solid var(--card-border, rgba(0,0,0,0.07))",
              background: "var(--bg, #f8f9fb)",
              display: "flex",
              flexDirection: "column",
              overflow: "visible",
              animation: "filterPanelIn 0.25s cubic-bezier(0.16,1,0.3,1)",
            }}>
              <ChartFilterPanel
                componentId={comp.id}
                chartType={comp.type}
                xCategories={xCategories}
                filter={modalFilter}
                onApply={applyModalFilter}
                onReset={resetModalFilter}
              />
            </div>
          )}

          {/* Right: chart iframe */}
          <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", minWidth: 0 }}>
            {displayHtml ? (
              <iframe
                srcDoc={injectTheme(displayHtml)}
                style={{ width: "100%", height: "100%", border: "none", display: "block" }}
                title={comp.title}
                sandbox="allow-scripts"
              />
            ) : comp.table_data?.length ? (
              <div style={{ flex: 1, overflow: "auto", padding: 16 }}>
                <DynamicDataTable
                  title={comp.title}
                  rows={comp.table_data}
                  columns={comp.table_columns}
                />
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}

// ─── ChartWrapper ─────────────────────────────────────────────────────────────

function ChartWrapper({
  comp,
  index,
  filterState,
  onEdit,
}: {
  comp: DashboardComponentResult;
  index: number;
  filterState: CompFilterState;
  onEdit?: (comp: DashboardComponentResult) => void;
}) {
  // data_table always spans the full grid width so columns have room to display.
  // Column count can vary, but even narrow tables look better at full width.
  const span        = comp.type === "data_table" ? 4 : (SPAN[comp.size] ?? 2);
  const displayHtml = filterState.filteredHtml ?? comp.plotly_html;

  // Fallback: if chart has no rendered HTML but has raw table_data, show as table
  const useTableFallback = comp.type !== "data_table" && !displayHtml && !!comp.table_data?.length;

  // Detect timestamp-clustering before rendering so we show an error instead of
  // a blank chart. Only run on the original HTML (not filtered), since filtering
  // already normalises the x-axis.
  const detectedError =
    !comp.error && !useTableFallback && comp.type !== "data_table" && comp.plotly_html
      ? (hasInvalidChartData(comp.plotly_html, comp.type) ? "Chart data could not be rendered correctly. Try refreshing to regenerate." : null)
      : null;

  const inner = comp.type === "data_table" || useTableFallback
    ? (
      <DynamicDataTable
        title={comp.title}
        rows={comp.table_data}
        columns={comp.table_columns}
        error={undefined}
      />
    ) : (
      <DynamicChart
        title={comp.title}
        plotly_html={detectedError ? undefined : displayHtml}
        size={comp.size}
        error={detectedError ?? comp.error}
        onEdit={onEdit ? () => onEdit(comp) : undefined}
      />
    );

  return (
    <div style={{
      gridColumn: `span ${span}`,
      animation: "dashIn 0.38s cubic-bezier(0.16,1,0.3,1) both",
      animationDelay: `${Math.min(index * 55, 420)}ms`,
    }}>
      {inner}
    </div>
  );
}

// ─── DynamicDashboard ─────────────────────────────────────────────────────────

export default function DynamicDashboard({
  orgId, dbId, dbType, schemaName, dbName, userId,
  reviewMode = false, dashboardMode = "static",
  allDatabases = [], selectedDb = null, onDbChange,
  onReviewConfirmed, onToggleReviewMode,
}: DynamicDashboardProps) {
  const { getSnapshot, saveSnapshot, clearSnapshot } = useDashboardState();
  const { toasts, showToast, dismiss } = useToast();

  // Restore from persistent snapshot if available for this dbId
  const snap        = getSnapshot(dbId);
  const hasSnapshot = (snap?.components.length ?? 0) > 0;

  const [components,        setComponents]        = useState<DashboardComponentResult[]>(hasSnapshot ? snap!.components : []);
  const [title,             setTitle]             = useState<string>(hasSnapshot ? snap!.title : "");
  const [isLoading,         setIsLoading]         = useState(!hasSnapshot);
  const [isCached,          setIsCached]          = useState(false);
  const [error,             setError]             = useState<string | null>(null);
  const [tokenUsage,        setTokenUsage]        = useState<DashboardTokenUsage | null>(null);
  const [selectedIds,       setSelectedIds]       = useState<Set<string>>(new Set());

  // Per-component client-side filter state
  const [compFilters, setCompFilters] = useState<Record<string, CompFilterState>>({});

  // Expanded modal state
  const [expandedComp, setExpandedComp] = useState<DashboardComponentResult | null>(null);

  const [liveRefreshing, setLiveRefreshing] = useState(false);

  // Customize KPI states
  const [isCustomizeOpen, setIsCustomizeOpen] = useState(false);

  // Review state
  const emptyReview: DashboardReviewState = { dashboard_status: "review_pending", confirmed_at: null, kpi_reviews: {} };
  const [reviewState, setReviewState] = useState<DashboardReviewState>(emptyReview);

  const handleSaveCustomization = (nextSelectedIds: Set<string>, nextComponents: DashboardComponentResult[]) => {
    const nextCompIds = new Set(nextComponents.map(c => c.id));
    // Use a single functional update on components so we can derive the merged
    // selected IDs inside the same closure, reading the authoritative prev state.
    setComponents(prev => {
      const dashboardOnly = prev.filter(c => !nextCompIds.has(c.id) && c.id.startsWith("custom_"));
      const merged = [...nextComponents, ...dashboardOnly];
      saveSnapshot({ dbId, components: merged, title: title || `AI Insights · ${dbName}` });
      saveDashboardLayout({ db_id: dbId, components: merged, title: title || `AI Insights · ${dbName}` })
        .catch(err => console.error("Failed to save layout:", err));
      return merged;
    });
    // Build selectedIds from the authoritative prev state so we never lose IDs
    // that handleWidgetAdded already added — even if the modal closure is stale.
    setSelectedIds(prev => {
      // Union of modal selections + dashboard's prev selections.
      // Restrict non-custom IDs to only those present in nextComponents
      // (removes orphan AI-generated IDs if the modal deleted a component).
      const merged = new Set([...nextSelectedIds, ...prev]);
      for (const id of merged) {
        if (!nextCompIds.has(id) && !id.startsWith("custom_")) merged.delete(id);
      }
      return merged;
    });
    userCustomizedRef.current = true;
    setIsCustomizeOpen(false);
  };

  // Called immediately when a widget is created inside the modal —
  // adds it to the main dashboard list and KPI selector without closing the modal
  const handleWidgetAdded = useCallback((widget: DashboardComponentResult) => {
    setComponents(prev => {
      const next = [...prev, widget];
      saveSnapshot({ dbId, components: next, title: title || `AI Insights · ${dbName}` });
      saveDashboardLayout({ db_id: dbId, components: next, title: title || `AI Insights · ${dbName}` })
        .catch(err => console.error("Failed to save layout:", err));
      return next;
    });
    setSelectedIds(prev => new Set([...prev, widget.id]));
    userCustomizedRef.current = true;
  }, [dbId, title, dbName, saveSnapshot]); // eslint-disable-line

  const abortRef          = useRef<AbortController | null>(null);
  const liveAbortRef      = useRef<AbortController | null>(null);
  const startStreamRef    = useRef<((forceRefresh?: boolean) => void) | null>(null);
  const userCustomizedRef = useRef(false); // true once user manually changes selection

  // ── Filter callback from the expanded modal ──────────────────────────────
  const handleModalFilterApplied = useCallback((
    compId: string,
    filter: ChartFilter,
    filteredRows: Record<string, unknown>[],
  ) => {
    const comp = components.find(c => c.id === compId);
    if (!comp || !comp.plotly_html) return;
    const xKey = comp._x_key ?? comp._label_key ?? (comp as any).x_key ?? (comp as any).label_key ?? "";
    const yKey = comp._y_key ?? comp._value_key ?? (comp as any).y_key ?? (comp as any).value_key ?? "";

    const isReset = filter.yMin === "" && filter.yMax === "" &&
      (filter.xMin ?? "") === "" && (filter.xMax ?? "") === "" &&
      filter.selectedCategories.length === 0 &&
      (filter.selectedIntervals ?? []).length === 0 &&
      Object.keys(filter.categoryColors ?? {}).length === 0;
    const filteredHtml = isReset
      ? null
      : (xKey && yKey ? buildFilteredHtml(comp.plotly_html, filteredRows, xKey, yKey, comp.type, filter) : null);

    setCompFilters(prev => ({
      ...prev,
      [compId]: { filteredHtml, filteredRows: isReset ? null : filteredRows, activeFilter: filter },
    }));
  }, [components]);

  // ── Auto-select top 4 KPIs + top 4 charts + 1 table ────────────────────
  useEffect(() => {
    if (userCustomizedRef.current) return; // user has manually adjusted — don't override
    const kpiIds   = components.filter(c => c.type === "kpi_card").slice(0, 4).map(c => c.id);
    const tableIds = components.filter(c => c.type === "data_table").slice(0, 1).map(c => c.id);
    const chartIds = components.filter(c => c.type !== "kpi_card" && c.type !== "data_table").slice(0, 5).map(c => c.id);
    const next = new Set([...kpiIds, ...chartIds, ...tableIds]);
    if (next.size > 0) setSelectedIds(next);
  }, [components]); // eslint-disable-line

  // ── Stream / refresh ─────────────────────────────────────────────────────
  const startStream = useCallback((forceRefresh = false) => {
    abortRef.current?.abort();
    setIsLoading(true);
    setError(null);
    setTokenUsage(null);
    if (forceRefresh) {
      clearSnapshot(dbId);
      setComponents([]);
      setSelectedIds(new Set());
      setCompFilters({});
    }

    let componentCount = 0;
    const streamed: DashboardComponentResult[] = [];

    const onEvent = (evt: DashboardStreamEvent) => {
      if (evt.type === "component") {
        componentCount++;
        streamed.push(evt.component);
        setComponents(prev => [...prev, evt.component]);
      } else if (evt.type === "done") {
        setTitle(evt.title);
        setIsCached(evt.cached);
        if (evt.token_usage) setTokenUsage(evt.token_usage);
        if (componentCount === 0 && !forceRefresh) {
          startStreamRef.current?.(true);
          return;
        }
        // Persist to context so re-mounting this component skips re-streaming
        saveSnapshot({ dbId, components: streamed, title: evt.title });
        setIsLoading(false);
      } else if (evt.type === "error") {
        setError(evt.message);
        showToast("error", toFriendlyError(evt.message));
        setIsLoading(false);
      }
    };

    const fn = forceRefresh ? refreshDashboard : streamDashboard;
    abortRef.current = fn({ org_id: orgId, db_id: dbId, db_type: dbType, schema_name: schemaName }, onEvent);
  }, [orgId, dbId, dbType, schemaName, saveSnapshot, clearSnapshot, showToast]); // eslint-disable-line

  useEffect(() => { startStreamRef.current = startStream; }, [startStream]);

  // Load review state whenever reviewMode is active and db/user is known
  useEffect(() => {
    if (!reviewMode || !orgId || !dbId || !userId) return;
    fetchReviewState({ org_id: orgId, db_id: dbId })
      .then(state => setReviewState(state))
      .catch(() => {});
  }, [reviewMode, orgId, dbId, userId]); // eslint-disable-line

  // Reset review to pending when dashboard regenerates
  const handleRefreshWithReview = () => {
    if (reviewMode && userId) {
      setReviewState(emptyReview);
    }
    userCustomizedRef.current = false;
    startStream(true);
  };

  // KPI review handlers — optimistic: update UI immediately, persist in background
  const handleKpiReview = (
    componentId: string,
    title: string,
    status: KpiReviewStatus,
    comment: string,
  ) => {
    if (!userId) return;

    // Update UI immediately
    setReviewState(prev => ({
      ...prev,
      kpi_reviews: {
        ...prev.kpi_reviews,
        [componentId]: { component_id: componentId, component_title: title, status, comment: comment || null, reviewed_at: new Date().toISOString() },
      },
    }));

    // Auto-hide rejected components from dashboard
    if (status === "rejected") {
      setSelectedIds(prev => {
        const next = new Set(prev);
        next.delete(componentId);
        return next;
      });
    } else if (status === "accepted") {
      // Restore to visible if previously hidden
      setSelectedIds(prev => new Set([...prev, componentId]));
    }

    // Only persist statuses the backend accepts — "unreviewed" is UI-only
    if (status !== "unreviewed") {
      submitKpiReview({ db_id: dbId, component_id: componentId, component_title: title, status, comment })
        .catch(() => showToast("error", "Failed to save review — changes may not persist"));
    }
  };

  const handleConfirmReview = () => {
    if (!userId) return;

    // Update UI immediately
    setReviewState(prev => ({ ...prev, dashboard_status: "confirmed", confirmed_at: new Date().toISOString() }));
    showToast("success", "Dashboard confirmed");
    onReviewConfirmed?.();

    // Persist in background
    confirmDashboard({ db_id: dbId })
      .catch(() => showToast("error", "Failed to save confirmation — changes may not persist"));
  };

  const handleRestoreKpi = (componentId: string) => {
    if (!userId) return;

    // Update UI immediately
    setReviewState(prev => {
      const next = { ...prev.kpi_reviews };
      delete next[componentId];
      return { ...prev, kpi_reviews: next };
    });
    setSelectedIds(prev => new Set([...prev, componentId]));

    // Persist in background
    restoreKpi({ db_id: dbId, component_id: componentId })
      .catch(() => showToast("error", "Failed to restore KPI — changes may not persist"));
  };

  // Skip streaming on mount if we already have a snapshot for this dbId
  useEffect(() => {
    if (!orgId || !dbId) return;
    if ((getSnapshot(dbId)?.components.length ?? 0) > 0) {
      setIsLoading(false);
      return;
    }
    const t = setTimeout(() => startStream(false), 0);
    return () => { clearTimeout(t); abortRef.current?.abort(); };
  }, [orgId, dbId]); // eslint-disable-line

  const handleRefresh = handleRefreshWithReview;

  // ── Real-time polling ────────────────────────────────────────────────────
  useEffect(() => {
    if (dashboardMode !== "realtime" || isLoading) return;

    // skipRoundsRef: when > 0, skip that many poll rounds before retrying.
    // Set to 2 on any error → waits 2 × 15s = 30s before next attempt.
    const skipRoundsRef = { current: 0 };

    const runLivePoll = () => {
      if (document.hidden) return; // pause when tab is not visible

      if (skipRoundsRef.current > 0) {
        skipRoundsRef.current -= 1;
        return;
      }

      liveAbortRef.current?.abort();
      setLiveRefreshing(true);

      const onEvent = (evt: DashboardStreamEvent) => {
        if (evt.type === "component") {
          setComponents(prev => prev.map(c => c.id === evt.component.id ? evt.component : c));
          // Evict from selectedIds if the refreshed component no longer has usable data.
          // Without this, a KPI that gained an error stays "selected" but renders nothing,
          // leaving a phantom slot in the grid count.
          if (!componentHasData(evt.component)) {
            setSelectedIds(prev => {
              if (!prev.has(evt.component.id)) return prev;
              const next = new Set(prev);
              next.delete(evt.component.id);
              return next;
            });
          }
        } else if (evt.type === "done") {
          setLiveRefreshing(false);
        } else if (evt.type === "error") {
          // Any error (incl. 429 rate-limit) → skip next 2 rounds (~30s cooldown)
          setLiveRefreshing(false);
          skipRoundsRef.current = 3;
        }
      };

      liveAbortRef.current = liveRefreshDashboard(
        { org_id: orgId, db_id: dbId, db_type: dbType, schema_name: schemaName },
        onEvent,
      );
    };

    const intervalId = setInterval(runLivePoll, LIVE_REFRESH_INTERVAL_MS);
    return () => {
      clearInterval(intervalId);
      liveAbortRef.current?.abort();
      setLiveRefreshing(false);
    };
  }, [dashboardMode, isLoading, orgId, dbId, dbType, schemaName]); // eslint-disable-line

  const handleSelectionChange = (ids: Set<string>) => {
    userCustomizedRef.current = true;
    setSelectedIds(ids);
  };

  // ── Derived display state ────────────────────────────────────────────────
  const busy        = isLoading;
  const kpiCards    = components.filter(c => c.type === "kpi_card");
  const chartComps  = components.filter(c => c.type !== "kpi_card");

  const visibleKpis = (selectedIds.size > 0
    ? kpiCards.filter(c => selectedIds.has(c.id))
    : kpiCards
  ).filter(c =>
    !c.error &&
    c.kpi_value !== null &&
    c.kpi_value !== undefined &&
    c.kpi_value !== "" &&
    reviewState.kpi_reviews[c.id]?.status !== "rejected"
  );

  const visibleCharts = (selectedIds.size > 0
    ? chartComps.filter(c => selectedIds.has(c.id))
    : chartComps
  ).filter(c => {
    if (reviewState.kpi_reviews[c.id]?.status === "rejected") return false;
    if (c.error) return false;
    if (c.type === "data_table") return !!c.table_data && c.table_data.length > 0;
    if (c.plotly_html) {
      if (hasInvalidChartData(c.plotly_html, c.type)) return false;
      return true;
    }
    return !!c.table_data && c.table_data.length > 0;
  });

  const kpiColCount  = Math.min(visibleKpis.length, 4);
  const showSkeleton = isLoading && components.length === 0;

  // ── Render ───────────────────────────────────────────────────────────────
  return (
    <div>
      <ToastContainer toasts={toasts} onClose={dismiss} />

      {/* ── Header ── */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Sparkles size={15} color="var(--primary)" />
          <DbSwitcher
            title={dbName}
            databases={allDatabases}
            selected={selectedDb}
            onChange={onDbChange ?? (() => {})}
          />
          {isCached && !busy && (
            <span style={{ fontSize: "0.66rem", color: "var(--muted)", fontWeight: 500, background: "rgba(0,0,0,0.05)", borderRadius: 4, padding: "2px 6px" }}>
              cached
            </span>
          )}
          {dashboardMode === "realtime" && (
            <span style={{
              display: "flex", alignItems: "center", gap: 4,
              fontSize: "0.65rem", fontWeight: 700, color: "#16a34a",
              background: "rgba(22,163,74,0.09)", border: "1px solid rgba(22,163,74,0.25)",
              borderRadius: 99, padding: "2px 7px",
            }}>
              <span style={{
                width: 6, height: 6, borderRadius: "50%", background: "#16a34a",
                animation: liveRefreshing ? "livePulse 0.8s ease-in-out infinite" : "livePulse 2s ease-in-out infinite",
              }} />
              Live
            </span>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {!showSkeleton && components.length > 0 && (
            <KpiSelector
              kpis={components
                .filter(c => {
                  if (reviewState.kpi_reviews[c.id]?.status === "rejected") return false;
                  if (c.error) return false;
                  if (c.type === "kpi_card") return c.kpi_value !== null && c.kpi_value !== undefined && c.kpi_value !== "";
                  if (c.type === "data_table") return Array.isArray(c.table_data) && c.table_data.length > 0;
                  if (c.plotly_html && hasInvalidChartData(c.plotly_html, c.type)) return false;
                  return !!(c.plotly_html || (Array.isArray(c.table_data) && c.table_data.length > 0));
                })
                .map(c => ({ id: c.id, title: c.title, type: c.type }))}
              selectedIds={selectedIds}
              onChange={handleSelectionChange}
              disabled={busy}
              label="KPIs"
              headerTitle="Configure Dashboard"
              reviewMode={reviewMode}
              kpiReviews={reviewState.kpi_reviews}
              onReviewSave={handleKpiReview}
            />
          )}

          {!showSkeleton && components.length > 0 && (
            <button
              onClick={() => setIsCustomizeOpen(true)}
              disabled={busy}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 5,
                fontSize: "0.72rem",
                fontWeight: 600,
                color: "var(--foreground)",
                background: "rgba(0,0,0,0.04)",
                border: "1px solid rgba(0,0,0,0.09)",
                borderRadius: 6,
                padding: "5px 10px",
                cursor: busy ? "not-allowed" : "pointer",
                opacity: busy ? 0.55 : 1,
                transition: "background 0.15s",
              }}
              onMouseEnter={e => {
                if (!busy) (e.currentTarget as HTMLButtonElement).style.background = "rgba(0,0,0,0.08)";
              }}
              onMouseLeave={e => {
                (e.currentTarget as HTMLButtonElement).style.background = "rgba(0,0,0,0.04)";
              }}
            >
              <Settings size={12} style={{ color: "#d97706" }} />
              Customize KPI
            </button>
          )}

          <button
            onClick={handleRefresh}
            disabled={busy}
            style={{
              display: "flex", alignItems: "center", gap: 5,
              fontSize: "0.72rem", fontWeight: 600, color: "var(--primary)",
              background: "var(--primary-bg)", border: "none", borderRadius: 6,
              padding: "5px 10px", cursor: busy ? "not-allowed" : "pointer",
              opacity: busy ? 0.55 : 1, transition: "opacity 0.15s",
            }}
          >
            <RefreshCw size={12} style={{ animation: busy ? "spin 1s linear infinite" : "none" }} />
            {isLoading ? "Generating…" : "Refresh"}
          </button>

          {reviewMode && !busy && components.length > 0 && (
            <button
              onClick={handleConfirmReview}
              style={{
                display: "flex", alignItems: "center", gap: 5,
                fontSize: "0.72rem", fontWeight: 600, color: "#fff",
                background: "#d97706", border: "none", borderRadius: 6,
                padding: "5px 10px", cursor: "pointer", transition: "background 0.15s",
              }}
              onMouseEnter={e => { (e.currentTarget as HTMLButtonElement).style.background = "#b45309"; }}
              onMouseLeave={e => { (e.currentTarget as HTMLButtonElement).style.background = "#d97706"; }}
            >
              <CheckCircle size={12} />
              Confirm
            </button>
          )}
        </div>
      </div>

      {showSkeleton ? (
        <GeneratingOverlay />
      ) :!isLoading && components.length === 0 ? (
        <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "14px 18px", borderRadius: 10, background: "rgba(245,124,0,0.07)", border: "1px solid rgba(245,124,0,0.2)", fontSize: "0.82rem", color: "#bf360c" }}>
          <AlertCircle size={15} style={{ flexShrink: 0 }} />
          No dashboard data could be generated. Make sure the database is synced and contains data, then click{" "}
          <strong style={{ marginLeft: 4, cursor: "pointer" }} onClick={handleRefresh}>Refresh</strong>.
        </div>
      ) : (
        <>
          {visibleKpis.length > 0 && (
            <div style={{ display: "grid", gridTemplateColumns: `repeat(${kpiColCount}, 1fr)`, gap: 12, marginBottom: 12 }}>
              {visibleKpis.map((comp, i) => (
                <div key={comp.id || `kpi-${i}`} style={{ animation: "dashIn 0.38s cubic-bezier(0.16,1,0.3,1) both", animationDelay: `${Math.min(i * 55, 220)}ms` }}>
                  <KpiCard title={comp.title} value={comp.kpi_value} format={comp.kpi_format} error={comp.error} icon={comp.icon} />
                </div>
              ))}
            </div>
          )}

          {visibleCharts.length > 0 && (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gridAutoFlow: "dense", gap: 12, alignItems: "stretch" }}>
              {visibleCharts.map((comp, i) => (
                <ChartWrapper
                  key={comp.id || `chart-${i}`}
                  comp={comp}
                  index={i}
                  filterState={compFilters[comp.id] ?? { filteredHtml: null, filteredRows: null, activeFilter: EMPTY_FILTER }}
                  onEdit={setExpandedComp}
                />
              ))}
            </div>
          )}
        </>
      )}

      {/* ── Expanded chart modal with left filter panel ── */}
      {expandedComp && (
        <ExpandedChartModal
          comp={expandedComp}
          filterState={compFilters[expandedComp.id] ?? { filteredHtml: null, filteredRows: null, activeFilter: EMPTY_FILTER }}
          onClose={() => setExpandedComp(null)}
          onFilterApplied={handleModalFilterApplied}
        />
      )}

      {/* ── Customize KPI Modal ── */}
      {isCustomizeOpen && (
        <CustomizeKpiModal
          components={components}
          selectedIds={selectedIds}
          dbId={dbId}
          dbType={dbType}
          schemaName={schemaName}
          onClose={() => setIsCustomizeOpen(false)}
          onSave={handleSaveCustomization}
          onWidgetAdded={handleWidgetAdded}
          reviewMode={reviewMode}
          kpiReviews={reviewState.kpi_reviews}
          onRestoreKpi={handleRestoreKpi}
          onToggleReviewMode={onToggleReviewMode}
        />
      )}

      <style>{`
        @keyframes spin           { to { transform: rotate(360deg); } }
        @keyframes dashIn         { from { opacity:0; transform:translateY(10px) scale(0.98); } to { opacity:1; transform:translateY(0) scale(1); } }
        @keyframes fadeIn         { from { opacity:0; } to { opacity:1; } }
        @keyframes modalSlideIn   { from { opacity:0; transform:translateY(8px) scale(0.98); } to { opacity:1; transform:translateY(0) scale(1); } }
        @keyframes filterPanelIn  { from { opacity:0; transform:translateX(-10px); } to { opacity:1; transform:translateX(0); } }
        @keyframes livePulse      { 0%,100% { opacity:1; transform:scale(1); } 50% { opacity:0.35; transform:scale(0.7); } }
        @keyframes genPulse       { 0%,100% { transform:scale(1); opacity:1; } 50% { transform:scale(1.1); opacity:0.75; } }
        @keyframes genFade        { from { opacity:0; transform:translateY(6px); } to { opacity:1; transform:translateY(0); } }
      `}</style>
    </div>
  );
}