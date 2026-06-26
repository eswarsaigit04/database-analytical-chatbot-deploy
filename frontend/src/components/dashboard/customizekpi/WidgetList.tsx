"use client";
import React from "react";
import { Settings, Play, Trash2 } from "lucide-react";
import type { DashboardComponentResult, DashboardComponentType, DashboardComponentSize } from "@/lib/types";

interface Props {
  localComponents: DashboardComponentResult[];
  localSelectedIds: Set<string>;
  editingId: string | null;
  runningQueries: Record<string, boolean>;
  onToggleSelect: (id: string) => void;
  onSetEditingId: (id: string | null) => void;
  onTitleChange: (id: string, v: string) => void;
  onTypeChange: (id: string, t: DashboardComponentType) => void;
  onSizeChange: (id: string, s: DashboardComponentSize) => void;
  onSqlChange: (id: string, sql: string) => void;
  onFormatChange: (id: string, fmt: "number" | "currency" | "percent" | "decimal") => void;
  onIconChange: (id: string, icon: string) => void;
  onRunQuery: (id: string) => void;
  onDelete: (id: string) => void;
}

const ICON_OPTIONS = [
  { label: "$", value: "dollar-sign" },
  { label: "%", value: "percent" },
  { label: "↗", value: "trending-up" },
  { label: "#", value: "users" },
  { label: "⚡", value: "activity" },
  { label: "🕒", value: "clock" },
  { label: "🛍️", value: "shopping-bag" },
  { label: "💼", value: "briefcase" },
  { label: "🎯", value: "target" },
];

function EditPanel({
  comp, runningQueries, isCustom,
  onTitleChange, onTypeChange, onSizeChange, onSqlChange,
  onFormatChange, onIconChange, onRunQuery, onDelete,
}: {
  comp: DashboardComponentResult;
  runningQueries: Record<string, boolean>;
  isCustom: boolean;
  onTitleChange: (id: string, v: string) => void;
  onTypeChange: (id: string, t: DashboardComponentType) => void;
  onSizeChange: (id: string, s: DashboardComponentSize) => void;
  onSqlChange: (id: string, sql: string) => void;
  onFormatChange: (id: string, fmt: "number" | "currency" | "percent" | "decimal") => void;
  onIconChange: (id: string, icon: string) => void;
  onRunQuery: (id: string) => void;
  onDelete: (id: string) => void;
}) {
  const LBL: React.CSSProperties = { fontSize: "0.62rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase" };
  const SEL: React.CSSProperties = { width: "100%", padding: "4px 8px", fontSize: "0.75rem", borderRadius: 4, border: "1px solid rgba(0,0,0,0.12)", background: "#fff", marginTop: 2, outline: "none" };

  return (
    <div style={{ margin: "4px 0 8px 22px", padding: 10, background: "#fff", border: "1px solid rgba(0,0,0,0.08)", borderRadius: 8, display: "flex", flexDirection: "column", gap: 8, boxShadow: "0 2px 8px rgba(0,0,0,0.04)" }}>
      {isCustom && (
        <div>
          <label style={LBL}>Widget Type</label>
          <select value={comp.type} onChange={e => onTypeChange(comp.id, e.target.value as DashboardComponentType)} style={SEL}>
            <option value="kpi_card">KPI Card</option>
            <option value="line_chart">Line Chart</option>
            <option value="bar_chart">Bar Chart</option>
            <option value="donut_chart">Donut Chart</option>
            <option value="data_table">Data Table</option>
            <option value="histogram">Histogram</option>
          </select>
        </div>
      )}

      <div>
        <label style={LBL}>Rename Title</label>
        <input type="text" value={comp.title} onChange={e => onTitleChange(comp.id, e.target.value)} style={{ ...SEL, display: "block" }} />
      </div>

      <div>
        <label style={LBL}>SQL Query</label>
        <textarea
          value={comp._sql || (comp as unknown as Record<string, unknown>).sql as string || ""}
          onChange={e => onSqlChange(comp.id, e.target.value)}
          rows={4}
          style={{ width: "100%", padding: "6px 8px", fontSize: "0.7rem", fontFamily: "monospace", borderRadius: 4, border: "1px solid rgba(0,0,0,0.12)", background: "#fafafa", marginTop: 2, outline: "none", resize: "vertical" }}
        />
        <button
          onClick={() => onRunQuery(comp.id)}
          disabled={runningQueries[comp.id]}
          style={{ marginTop: 6, display: "flex", alignItems: "center", justifyContent: "center", gap: 4, width: "100%", padding: "5px", fontSize: "0.7rem", fontWeight: 600, borderRadius: 4, border: "1px solid rgba(99,102,241,0.3)", background: runningQueries[comp.id] ? "#f3f4f6" : "rgba(99,102,241,0.06)", color: "var(--primary)", cursor: runningQueries[comp.id] ? "not-allowed" : "pointer" }}
        >
          <Play size={10} /> {runningQueries[comp.id] ? "Running Query..." : "Run Query & Preview"}
        </button>
        {comp.error && <p style={{ margin: "4px 0 0 0", fontSize: "0.65rem", color: "#ef4444", wordBreak: "break-all" }}>{comp.error}</p>}
      </div>

      {comp.type === "kpi_card" && (
        <>
          <div>
            <label style={LBL}>Format</label>
            <select value={comp.kpi_format || "number"} onChange={e => onFormatChange(comp.id, e.target.value as "number" | "currency" | "percent" | "decimal")} style={SEL}>
              <option value="number">Number</option>
              <option value="currency">Currency ($)</option>
              <option value="percent">Percent (%)</option>
              <option value="decimal">Decimal (.00)</option>
            </select>
          </div>
          <div>
            <label style={LBL}>Icon Style</label>
            <div style={{ display: "flex", gap: 4, marginTop: 4, flexWrap: "wrap" }}>
              {ICON_OPTIONS.map(opt => {
                const isSelected = comp.icon === opt.value ||
                  (!comp.icon && opt.value === "dollar-sign" && comp.kpi_format === "currency") ||
                  (!comp.icon && opt.value === "trending-up" && comp.kpi_format === "percent") ||
                  (!comp.icon && opt.value === "users" && comp.kpi_format === "number");
                return (
                  <button key={opt.value} onClick={() => onIconChange(comp.id, opt.value)} style={{ padding: "3px 6px", fontSize: "0.68rem", borderRadius: 4, border: isSelected ? "1px solid var(--primary)" : "1px solid rgba(0,0,0,0.08)", background: isSelected ? "var(--primary-bg)" : "#fff", color: isSelected ? "var(--primary)" : "var(--foreground)", cursor: "pointer" }}>
                    {opt.label}
                  </button>
                );
              })}
            </div>
          </div>
        </>
      )}

      {(comp.type === "line_chart" || comp.type === "bar_chart" || comp.type === "donut_chart" || comp.type === "data_table") && (
        <div>
          <label style={LBL}>Size</label>
          <div style={{ display: "flex", gap: 4, marginTop: 4 }}>
            {(["small", "medium", "large"] as DashboardComponentSize[]).map(sz => (
              <button key={sz} onClick={() => onSizeChange(comp.id, sz)} style={{ flex: 1, padding: "4px", fontSize: "0.7rem", borderRadius: 4, border: comp.size === sz ? "1px solid var(--primary)" : "1px solid rgba(0,0,0,0.1)", background: comp.size === sz ? "var(--primary-bg)" : "#fff", color: comp.size === sz ? "var(--primary)" : "var(--foreground)", cursor: "pointer" }}>
                {sz}
              </button>
            ))}
          </div>
        </div>
      )}

      {isCustom && (
        <button onClick={() => onDelete(comp.id)} style={{ marginTop: 8, display: "flex", alignItems: "center", justifyContent: "center", gap: 4, width: "100%", padding: "5px", fontSize: "0.7rem", fontWeight: 600, borderRadius: 4, border: "none", background: "#fef2f2", color: "#ef4444", cursor: "pointer" }}>
          <Trash2 size={11} /> Delete Custom Widget
        </button>
      )}
    </div>
  );
}

function WidgetGroup({
  label, items, localSelectedIds, editingId, runningQueries,
  onToggleSelect, onSetEditingId, onTitleChange, onTypeChange, onSizeChange,
  onSqlChange, onFormatChange, onIconChange, onRunQuery, onDelete,
}: {
  label: string;
  items: DashboardComponentResult[];
} & Omit<Props, "localComponents">) {
  if (items.length === 0) return null;
  return (
    <div>
      <p style={{ fontSize: "0.65rem", fontWeight: 700, color: "var(--primary)", textTransform: "uppercase", letterSpacing: "0.03em", marginBottom: 8 }}>
        {label}
      </p>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {items.map(comp => {
          const isChecked = localSelectedIds.has(comp.id);
          const isCustom = comp.id.startsWith("custom_");
          return (
            <div key={comp.id} style={{ display: "flex", flexDirection: "column" }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "6px 8px", borderRadius: 6, background: isChecked ? "rgba(99,102,241,0.04)" : "transparent" }}>
                <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", flex: 1, minWidth: 0, userSelect: "none" }}>
                  <input type="checkbox" checked={isChecked} onChange={() => onToggleSelect(comp.id)} style={{ accentColor: "var(--primary)", width: 14, height: 14 }} />
                  <span style={{ fontSize: "0.76rem", fontWeight: isChecked ? 600 : 400, color: "var(--foreground)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                    {comp.title}
                    {isCustom && <span style={{ fontSize: "0.6rem", color: "var(--primary)", background: "rgba(99,102,241,0.1)", padding: "1px 4px", borderRadius: 4, marginLeft: 4 }}>custom</span>}
                  </span>
                </label>
                <button onClick={() => onSetEditingId(editingId === comp.id ? null : comp.id)} style={{ background: "none", border: "none", cursor: "pointer", padding: 4, borderRadius: 4, color: editingId === comp.id ? "var(--primary)" : "var(--muted)", display: "flex", alignItems: "center", justifyContent: "center" }}>
                  <Settings size={13} />
                </button>
              </div>
              {editingId === comp.id && (
                <EditPanel comp={comp} runningQueries={runningQueries} isCustom={isCustom} onTitleChange={onTitleChange} onTypeChange={onTypeChange} onSizeChange={onSizeChange} onSqlChange={onSqlChange} onFormatChange={onFormatChange} onIconChange={onIconChange} onRunQuery={onRunQuery} onDelete={onDelete} />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function WidgetList({
  localComponents, localSelectedIds, editingId, runningQueries,
  onToggleSelect, onSetEditingId, onTitleChange, onTypeChange, onSizeChange,
  onSqlChange, onFormatChange, onIconChange, onRunQuery, onDelete,
}: Props) {
  const kpisList    = localComponents.filter(c => c.type === "kpi_card" && c.id.startsWith("custom_"));
  const chartsList  = localComponents.filter(c => c.type !== "kpi_card" && c.type !== "data_table" && c.id.startsWith("custom_"));
  const tablesList  = localComponents.filter(c => c.type === "data_table" && c.id.startsWith("custom_"));
  const isEmpty = kpisList.length === 0 && chartsList.length === 0 && tablesList.length === 0;

  const sharedProps = { localSelectedIds, editingId, runningQueries, onToggleSelect, onSetEditingId, onTitleChange, onTypeChange, onSizeChange, onSqlChange, onFormatChange, onIconChange, onRunQuery, onDelete };

  return (
    <>
      <div style={{ display: "flex", flexDirection: "column", gap: 6, borderTop: "1px solid rgba(0,0,0,0.06)", paddingTop: 14, marginTop: 4 }}>
        <p style={{ fontSize: "0.68rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase", letterSpacing: "0.05em", margin: 0 }}>Your Custom Widgets</p>
        <span style={{ fontSize: "0.68rem", color: "var(--muted)" }}>Toggle widgets on/off and click the gear icon to customize queries, titles, formats, or icons.</span>
      </div>

      {isEmpty && (
        <div style={{ padding: "24px 12px", textAlign: "center", border: "1px dashed rgba(0,0,0,0.1)", borderRadius: 12, background: "#fff", display: "flex", flexDirection: "column", alignItems: "center", gap: 8, marginTop: 10 }}>
          <Settings size={20} style={{ color: "var(--muted)", opacity: 0.6 }} />
          <span style={{ fontSize: "0.78rem", fontWeight: 600, color: "var(--foreground)" }}>No Custom Widgets</span>
          <span style={{ fontSize: "0.7rem", color: "var(--muted)", lineHeight: 1.4 }}>Use the tools above to create your first custom KPI, chart, or data table widget.</span>
        </div>
      )}

      <WidgetGroup label="KPI Cards"       items={kpisList}   {...sharedProps} />
      <WidgetGroup label="Charts & Visuals" items={chartsList}  {...sharedProps} />
      <WidgetGroup label="Data Tables"      items={tablesList}  {...sharedProps} />
    </>
  );
}
