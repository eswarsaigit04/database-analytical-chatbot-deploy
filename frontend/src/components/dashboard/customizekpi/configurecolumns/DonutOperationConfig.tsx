"use client";
import React from "react";
import type { ColMeta } from "../colHelpers";

// Rule 18–23: valid donut operations
// Count, Percentage — always eligible (no measure col needed)
// Sum — eligible only when measure col selected (Rule 21)
// Average — eligible with warning: slices don't sum to a meaningful whole (Rule 22)
// Min / Max / Median / Percentile — excluded entirely (Rule 23)
export type DonutOperation = "count" | "percent" | "sum" | "average";

const SELECT_STYLE: React.CSSProperties = {
  width: "100%", padding: "6px 8px", borderRadius: 6,
  border: "1px solid #cbd5e1", fontSize: "0.72rem", outline: "none",
};

interface Props {
  // Rule 24: disabled until a valid category column is selected
  categoryColSelected: boolean;

  // All table columns — filtered to numeric for measure dropdown (Rule 14)
  measureCols: ColMeta[];

  // Rule 17: selected category column name — excluded from measure dropdown
  selectedXCol: string;

  measureCol: string;
  setMeasureCol: (v: string) => void;

  operation: DonutOperation;
  setOperation: (v: DonutOperation) => void;
}

const OP_BUTTONS: { value: DonutOperation; label: string; requiresMeasure: boolean }[] = [
  { value: "count",   label: "Count",       requiresMeasure: false },
  { value: "percent", label: "Percentage %", requiresMeasure: false },
  { value: "sum",     label: "Sum",          requiresMeasure: true  },
  { value: "average", label: "Average ⚠",   requiresMeasure: true  },
  // Min / Max / Median — not included (Rule 23: hard excluded)
];

export function DonutOperationConfig({
  categoryColSelected,
  measureCols, selectedXCol,
  measureCol, setMeasureCol,
  operation, setOperation,
}: Props) {
  const disabled = !categoryColSelected; // Rule 24

  const availableOps = OP_BUTTONS.filter(op => !op.requiresMeasure || Boolean(measureCol));

  // Auto-fall-back if current op needs measure but measure was cleared
  const effectiveOp: DonutOperation = availableOps.some(o => o.value === operation)
    ? operation
    : "count";

  // Eligible measure cols: numeric, not same as category col (Rule 17)
  const eligibleMeasureCols = measureCols.filter(c => c.name !== selectedXCol);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>

      {/* Optional measure column — Rule 14 */}
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: disabled ? "var(--muted)" : "var(--foreground)" }}>
          Measure Column
          <span style={{ fontWeight: 400, color: "var(--muted)", marginLeft: 4 }}>(optional — for Sum / Average)</span>
        </label>
        <select
          value={measureCol}
          disabled={disabled}
          onChange={e => {
            setMeasureCol(e.target.value);
            // If a measure-requiring op was selected but measure is cleared, reset to count
            if (!e.target.value && (operation === "sum" || operation === "average")) {
              setOperation("count");
            }
          }}
          style={{ ...SELECT_STYLE, opacity: disabled ? 0.5 : 1, cursor: disabled ? "not-allowed" : "auto" }}
        >
          <option value="">None — use row count</option>
          {eligibleMeasureCols.map(c => (
            <option key={c.name} value={c.name}>{c.name} ({c.type || "numeric"})</option>
          ))}
        </select>
        {eligibleMeasureCols.length === 0 && !disabled && (
          <span style={{ fontSize: "0.62rem", color: "var(--muted)" }}>
            No numeric columns available in this table.
          </span>
        )}
      </div>

      {/* Operation selector — Rules 18, 20, 21, 22, 23
          Sum / Average are hidden entirely until a measure column is selected.
          Only Count and Percentage are visible by default. */}
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <label style={{ fontSize: "0.68rem", fontWeight: 600, color: disabled ? "var(--muted)" : "var(--foreground)" }}>
          Display As
        </label>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
          {availableOps.map(op => {
            const isSelected = effectiveOp === op.value;
            return (
              <button
                key={op.value}
                type="button"
                disabled={disabled}
                onClick={() => setOperation(op.value)}
                title={op.value === "average" ? "⚠ Average slices don't sum to a meaningful whole — consider Sum or Count" : undefined}
                style={{
                  padding: "5px 10px",
                  borderRadius: 6,
                  border: isSelected ? "1px solid var(--primary, #6366f1)" : "1px solid #cbd5e1",
                  background: isSelected ? "rgba(99,102,241,0.08)" : disabled ? "rgba(0,0,0,0.03)" : "#fff",
                  color: isSelected ? "var(--primary, #6366f1)" : disabled ? "var(--muted)" : "var(--foreground)",
                  fontSize: "0.7rem",
                  fontWeight: isSelected ? 700 : 400,
                  cursor: disabled ? "not-allowed" : "pointer",
                  transition: "all 0.15s",
                  opacity: disabled ? 0.5 : 1,
                }}
              >
                {op.label}
              </button>
            );
          })}
        </div>

        {/* Rule 22: average warning */}
        {effectiveOp === "average" && (
          <div style={{ fontSize: "0.63rem", color: "#d97706", background: "rgba(245,158,11,0.08)", border: "1px solid rgba(245,158,11,0.2)", borderRadius: 5, padding: "5px 8px", marginTop: 2 }}>
            ⚠ Average values per slice do not add up to a meaningful total — slices won't represent proportional shares. Consider using Sum or Count instead.
          </div>
        )}

        {/* Rule 24 hint when no category selected */}
        {disabled && (
          <span style={{ fontSize: "0.62rem", color: "var(--muted)" }}>
            Select a category column first to configure operations.
          </span>
        )}
      </div>
    </div>
  );
}
