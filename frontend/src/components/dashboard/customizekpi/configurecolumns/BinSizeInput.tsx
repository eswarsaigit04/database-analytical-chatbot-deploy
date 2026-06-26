"use client";
import React from "react";

interface Props {
  value: string;
  onChange: (v: string) => void;
}

export function BinSizeInput({ value, onChange }: Props) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
        Interval Range (Bin Size)
      </label>
      <input
        type="number"
        min="1"
        step="any"
        value={value}
        onChange={e => onChange(e.target.value)}
        placeholder="e.g. 5 or 10"
        style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
      />
    </div>
  );
}
