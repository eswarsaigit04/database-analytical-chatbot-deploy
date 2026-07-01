"use client";
import React from "react";
import type { ColMeta } from "../colHelpers";

const SELECT_STYLE: React.CSSProperties = {
  width: "100%", padding: "6px 8px", borderRadius: 6,
  border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none",
};

interface Props {
  yCols: ColMeta[];
  selectedYCol: string;
  onChange: (v: string) => void;
  widgetType?: string;
}

export function YColDropdown({ yCols, selectedYCol, onChange, widgetType }: Props) {
  const showCount = widgetType !== "scatter_chart";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
        Value Column (Y-Axis / Metric)
      </label>
      <select value={selectedYCol} onChange={e => onChange(e.target.value)} style={SELECT_STYLE}>
        {showCount ? (
          <option value="*">Count (*)</option>
        ) : (
          <option value="">Select Y-Axis Column...</option>
        )}
        {yCols.map(c => (
          <option key={c.name} value={c.name}>{c.name}</option>
        ))}
      </select>
    </div>
  );
}
