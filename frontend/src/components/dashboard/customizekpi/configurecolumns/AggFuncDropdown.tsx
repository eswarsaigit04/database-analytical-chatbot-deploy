"use client";
import React from "react";

const SELECT_STYLE: React.CSSProperties = {
  width: "100%", padding: "6px 8px", borderRadius: 6,
  border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none",
};

interface Props {
  selectedAgg: string;
  onChange: (v: string) => void;
}

export function AggFuncDropdown({ selectedAgg, onChange }: Props) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
        Aggregation Function
      </label>
      <select value={selectedAgg} onChange={e => onChange(e.target.value)} style={SELECT_STYLE}>
        <option value="COUNT">COUNT (Total items)</option>
        <option value="SUM">SUM (Total value)</option>
        <option value="AVG">AVG (Average value)</option>
        <option value="MIN">MIN (Minimum value)</option>
        <option value="MAX">MAX (Maximum value)</option>
      </select>
    </div>
  );
}
