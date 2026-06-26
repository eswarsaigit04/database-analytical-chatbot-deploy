"use client";
import React from "react";

export type CountPctMode = "count" | "percent";

interface Props {
  value: CountPctMode;
  onChange: (v: CountPctMode) => void;
}

export function CountPctToggle({ value, onChange }: Props) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>
        Display As
      </label>
      <div style={{ display: "flex", gap: 6 }}>
        {(["count", "percent"] as CountPctMode[]).map(opt => (
          <button
            key={opt}
            type="button"
            onClick={() => onChange(opt)}
            style={{
              flex: 1,
              padding: "6px 8px",
              borderRadius: 6,
              border: value === opt ? "1px solid var(--primary, #6366f1)" : "1px solid #cbd5e1",
              background: value === opt ? "rgba(99,102,241,0.08)" : "#fff",
              color: value === opt ? "var(--primary, #6366f1)" : "var(--foreground)",
              fontSize: "0.72rem",
              fontWeight: value === opt ? 700 : 400,
              cursor: "pointer",
              transition: "all 0.15s",
              textTransform: "capitalize",
            }}
          >
            {opt === "count" ? "Count" : "Percentage (%)"}
          </button>
        ))}
      </div>
    </div>
  );
}
