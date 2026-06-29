"use client";
import React from "react";
import { Database, Save, Loader2, Eye, Info } from "lucide-react";
import type { DashboardComponentType, DashboardComponentSize } from "@/lib/types";
import type { BuilderState } from "./useWidgetBuilder";
import { ConfigureColumns } from "./configurecolumns";

type Props = BuilderState;

const isChartType = (t: string) => t !== "kpi_card" && t !== "data_table";

export function BuilderPanel(s: Props) {
  // L1 Rule 1: table must have at least 1 row
  const tableEmpty = s.selectedTable && s.totalRows === 0;
  // L2A Rule 1: charts need ≥ 2 rows
  const tooFewForChart = s.selectedTable && s.totalRows === 1 && isChartType(s.widgetType);

  const isDisabled =
    !s.selectedTable || s.saveGenerating ||
    Boolean(tableEmpty) ||
    Boolean(tooFewForChart) ||
    (isChartType(s.widgetType) && !s.selectedXCol) ||
    (s.widgetType === "data_table" && s.tableAggMode && !s.tableAggCol);

  const isSaveDisabled = isDisabled || !s.previewWidget;

  return (
    <div style={{ background: "#ffffff", border: "1px solid rgba(0,0,0,0.06)", borderRadius: 14, padding: "16px", boxShadow: "var(--shadow-sm)", display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, borderBottom: "1px solid rgba(0,0,0,0.05)", paddingBottom: 8 }}>
        <Database size={15} style={{ color: "var(--primary)" }} />
        <span style={{ fontSize: "0.85rem", fontWeight: 700, color: "var(--foreground)" }}>Manual Widget Builder</span>
      </div>

      {/* Step 1: Widget Type */}
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <label style={{ fontSize: "0.7rem", fontWeight: 600, color: "var(--muted)" }}>1. Select Widget Type</label>
        <select
          value={s.widgetType}
          onChange={e => {
            s.setWidgetType(e.target.value as DashboardComponentType);
            s.resetSelections();
          }}
          style={{ width: "100%", padding: "7px 10px", borderRadius: 8, border: "1px solid var(--input-border, #cbd5e1)", background: "var(--input-bg, #ffffff)", fontSize: "0.75rem", outline: "none", fontFamily: "inherit", fontWeight: 600 }}
        >
          <option value="kpi_card">KPI Card (Single Value)</option>
          <option value="line_chart">Line Chart</option>
          <option value="bar_chart">Bar Chart</option>
          <option value="donut_chart">Donut Chart</option>
          <option value="pie_chart">Pie Chart</option>
          <option value="data_table">Data Table</option>
          <option value="histogram">Histogram</option>
          <option value="scatter_chart">Scatter Chart</option>
        </select>
      </div>

      {/* Step 2: Target Table */}
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <label style={{ fontSize: "0.7rem", fontWeight: 600, color: "var(--muted)" }}>2. Select Table</label>
        {s.schemaLoading ? (
          <div style={{ fontSize: "0.72rem", color: "var(--muted)", display: "flex", alignItems: "center", gap: 5 }}>
            <Loader2 size={12} className="spin" /> Loading tables...
          </div>
        ) : (
          <select
            value={s.selectedTable}
            onChange={e => {
              s.setSelectedTable(e.target.value);
              s.resetSelections();
            }}
            style={{ width: "100%", padding: "7px 10px", borderRadius: 8, border: "1px solid var(--input-border, #cbd5e1)", background: "var(--input-bg, #ffffff)", fontSize: "0.75rem", outline: "none", fontFamily: "inherit" }}
          >
            <option value="">-- Choose a table --</option>
            {s.schemaTables.map(t => (
              <option key={t.table_name} value={t.table_name}>{t.table_name}</option>
            ))}
          </select>
        )}
      </div>

      {/* L1 Rule 1 — table is empty */}
      {tableEmpty && (
        <div style={{ padding: "8px 12px", borderRadius: 7, background: "rgba(239,68,68,0.07)", border: "1px solid rgba(239,68,68,0.2)", fontSize: "0.68rem", color: "#b91c1c" }}>
          This table has 0 rows — no widgets can be built from an empty table.
        </div>
      )}

      {/* L2A Rule 1 — too few rows for a chart */}
      {tooFewForChart && (
        <div style={{ padding: "8px 12px", borderRadius: 7, background: "rgba(245,158,11,0.07)", border: "1px solid rgba(245,158,11,0.2)", fontSize: "0.68rem", color: "#92400e" }}>
          Charts need at least 2 rows. This table has 1 row — use a KPI Card or Data Table instead.
        </div>
      )}

      {/* Step 3: Configure Columns */}
      {s.selectedTable && !tableEmpty && <ConfigureColumns {...s} />}

      {/* Step 4: Size — hidden for kpi_card (always small) */}
      {s.selectedTable && !tableEmpty && s.widgetType !== "kpi_card" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <label style={{ fontSize: "0.7rem", fontWeight: 600, color: "var(--muted)" }}>4. Widget Size</label>
          <div style={{ display: "flex", gap: 6 }}>
            {(["small", "medium", "large"] as DashboardComponentSize[]).map(sz => (
              <button
                key={sz}
                onClick={() => s.setSelectedSize(sz)}
                style={{
                  flex: 1, padding: "6px 0", borderRadius: 7, fontSize: "0.72rem", fontWeight: 600,
                  border: s.selectedSize === sz ? "1.5px solid var(--primary)" : "1px solid rgba(0,0,0,0.12)",
                  background: s.selectedSize === sz ? "var(--primary-bg, rgba(99,102,241,0.08))" : "#ffffff",
                  color: s.selectedSize === sz ? "var(--primary)" : "var(--muted)",
                  cursor: "pointer", transition: "all 0.15s",
                }}
              >
                {sz.charAt(0).toUpperCase() + sz.slice(1)}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Preview + Save buttons */}
      <div style={{ display: "flex", gap: 8 }}>
        <button
          onClick={s.handlePreviewWidget}
          disabled={isDisabled || s.previewGenerating}
          style={{
            flex: 1, padding: "8px 10px", borderRadius: 8,
            border: "1px solid var(--primary, #6366f1)",
            background: (isDisabled || s.previewGenerating) ? "var(--muted-light, #e2e8f0)" : "transparent",
            color: (isDisabled || s.previewGenerating) ? "var(--muted, #94a3b8)" : "var(--primary, #6366f1)",
            fontWeight: 700, fontSize: "0.74rem",
            cursor: (isDisabled || s.previewGenerating) ? "not-allowed" : "pointer",
            display: "flex", alignItems: "center", justifyContent: "center", gap: 5,
            transition: "all 0.2s ease",
          }}
        >
          {s.previewGenerating ? <><Loader2 size={12} className="spin" /> Previewing...</> : <><Eye size={12} /> Preview</>}
        </button>
        <button
          onClick={s.handleSaveWidget}
          disabled={isSaveDisabled || s.saveGenerating}
          style={{
            flex: 1, padding: "8px 10px", borderRadius: 8, border: "none",
            background: (isSaveDisabled || s.saveGenerating) ? "var(--muted-light, #e2e8f0)" : "var(--primary, #6366f1)",
            color: (isSaveDisabled || s.saveGenerating) ? "var(--muted, #94a3b8)" : "#ffffff",
            fontWeight: 700, fontSize: "0.74rem",
            cursor: (isSaveDisabled || s.saveGenerating) ? "not-allowed" : "pointer",
            display: "flex", alignItems: "center", justifyContent: "center", gap: 5,
            transition: "all 0.2s ease",
          }}
        >
          {s.saveGenerating ? <><Loader2 size={12} className="spin" /> Saving...</> : <><Save size={12} /> Save</>}
        </button>
      </div>

      {/* Backend error from last Preview attempt */}
      {s.previewError && (
        <div style={{ padding: "8px 12px", borderRadius: 8, background: "rgba(239,68,68,0.06)", border: "1px solid rgba(239,68,68,0.25)", fontSize: "0.68rem", color: "#b91c1c", lineHeight: 1.5, wordBreak: "break-word" }}>
          <strong>Preview failed:</strong> {s.previewError}
        </div>
      )}

      {/* Hint */}
      <div style={{ display: "flex", alignItems: "flex-start", gap: 6, padding: "6px 8px", borderRadius: 6, background: "rgba(99,102,241,0.04)", border: "1px solid rgba(99,102,241,0.1)" }}>
        <Info size={11} style={{ color: "var(--primary, #6366f1)", flexShrink: 0, marginTop: 1 }} />
        <span style={{ fontSize: "0.63rem", color: "var(--muted)", lineHeight: 1.45 }}>
          Click <strong style={{ color: "var(--foreground)" }}>Preview</strong> to see how the widget will look. Choose a size, then click <strong style={{ color: "var(--foreground)" }}>Save</strong> to add it to your dashboard.
        </span>
      </div>
    </div>
  );
}
