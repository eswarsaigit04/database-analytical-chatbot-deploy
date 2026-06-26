"use client";
import React from "react";
import type { DashboardComponentType } from "@/lib/types";
import type { ColMeta } from "../colHelpers";

const SELECT_STYLE: React.CSSProperties = {
  width: "100%", padding: "6px 8px", borderRadius: 6,
  border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none",
};

const LABELS: Partial<Record<DashboardComponentType, string>> = {
  donut_chart:   "Category Column",
  histogram:     "Numeric Column (X-Axis)",
  scatter_chart: "X Column (Numeric)",
};

interface Props {
  widgetType: DashboardComponentType;
  xCols: ColMeta[];
  selectedXCol: string;
  onChange: (v: string) => void;
  // Soft warn messages keyed by column name (Rule 3 — crowded / top-N)
  warnings?: Record<string, string>;
}

export function XColDropdown({ widgetType, xCols, selectedXCol, onChange, warnings = {} }: Props) {
  const label = LABELS[widgetType] ?? "Label Column (X-Axis / Category)";
  const activeWarning = selectedXCol ? warnings[selectedXCol] : undefined;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>{label}</label>
      <select value={selectedXCol} onChange={e => onChange(e.target.value)} style={SELECT_STYLE}>
        <option value="">-- Select Column --</option>
        {xCols.map(c => {
          const hasWarn = Boolean(warnings[c.name]);
          return (
            <option key={c.name} value={c.name}>
              {hasWarn ? "⚠ " : ""}{c.name}{c.type ? ` (${c.type})` : ""}
            </option>
          );
        })}
      </select>

      {/* Inline warning for the currently selected column */}
      {activeWarning && (
        <div style={{ fontSize: "0.63rem", color: "#d97706", background: "rgba(245,158,11,0.08)", border: "1px solid rgba(245,158,11,0.2)", borderRadius: 5, padding: "5px 8px" }}>
          ⚠ {activeWarning}
        </div>
      )}
    </div>
  );
}
