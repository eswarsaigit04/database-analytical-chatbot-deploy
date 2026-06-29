"use client";
import React from "react";

interface Props {
  value: string;
  onChange: (v: string) => void;
  suggested?: string;
}

export function BinSizeInput({ value, onChange, suggested }: Props) {
  const isAutoFilled = suggested && value === suggested;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
          Interval Range (Bin Size)
        </label>
        {isAutoFilled && (
          <span style={{ fontSize: "0.6rem", color: "var(--primary)", background: "rgba(99,102,241,0.08)", border: "1px solid rgba(99,102,241,0.15)", borderRadius: 99, padding: "1px 6px" }}>
            auto-suggested
          </span>
        )}
      </div>
      <input
        type="number"
        min="1"
        step="any"
        value={value}
        onChange={e => onChange(e.target.value)}
        placeholder={suggested ? `Suggested: ${suggested}` : "e.g. 5 or 10"}
        style={{ width: "100%", padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none" }}
      />
    </div>
  );
}
