"use client";
import React from "react";
import type { ColMeta } from "../colHelpers";

const SELECT_STYLE: React.CSSProperties = {
  width: "100%", padding: "6px 8px", borderRadius: 6,
  border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none",
};

interface Props {
  valCols: ColMeta[];
  selectedValCol: string;
  onChange: (v: string) => void;
}

export function ValColDropdown({ valCols, selectedValCol, onChange }: Props) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Value Column</label>
      <select value={selectedValCol} onChange={e => onChange(e.target.value)} style={SELECT_STYLE}>
        <option value="*">All Columns (*)</option>
        {valCols.map(c => (
          <option key={c.name} value={c.name}>{c.name} ({c.type || "unknown"})</option>
        ))}
      </select>
    </div>
  );
}
