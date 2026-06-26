"use client";
import { X, Eye } from "lucide-react";
import type { DashboardComponentResult, DashboardComponentSize } from "@/lib/types";
import { KpiCard } from "../dynamic/KpiCard";
import { DynamicChart } from "../dynamic/DynamicChart";
import { DynamicDataTable } from "../dynamic/DynamicDataTable";

// Mirrors dashboard's 4-col grid: small=1col, medium=2col, large=4col
const SIZE_WIDTH: Record<DashboardComponentSize, string> = {
  small:  "25%",
  medium: "50%",
  large:  "100%",
};

interface Props {
  previewWidget?: DashboardComponentResult | null;
  onClearPreview?: () => void;
}

export function PreviewPanel({ previewWidget, onClearPreview }: Props) {
  // Size is stamped onto previewWidget when Preview is clicked — not live
  const effectiveSize: DashboardComponentSize = (previewWidget?.size as DashboardComponentSize) ?? "medium";
  return (
    <div style={{
      flex: 1, overflowY: "auto", padding: "24px",
      background: "#f1f5f9", display: "flex", flexDirection: "column", gap: 16,
    }}>
      <div style={{
        fontSize: "0.7rem", color: "var(--muted)", textTransform: "uppercase",
        letterSpacing: "0.06em", fontWeight: 700,
        borderBottom: "1px solid rgba(0,0,0,0.06)", paddingBottom: 8, marginBottom: 8,
        display: "flex", justifyContent: "space-between", alignItems: "center",
      }}>
        <span>Live Preview</span>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 20, flex: 1, justifyContent: !previewWidget ? "center" : "flex-start", alignItems: !previewWidget ? "center" : "stretch" }}>

        {/* Builder preview slot — always overwrites when Preview is clicked */}
        {previewWidget ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
              <span style={{ fontSize: "0.65rem", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.06em", color: "var(--primary)" }}>Builder Preview</span>
              <span style={{ fontSize: "0.6rem", color: "var(--muted)", background: "rgba(99,102,241,0.08)", border: "1px solid rgba(99,102,241,0.15)", borderRadius: 99, padding: "1px 7px" }}>
                not saved yet
              </span>
              <span style={{ fontSize: "0.6rem", fontWeight: 600, color: "var(--primary)", background: "rgba(99,102,241,0.06)", border: "1px solid rgba(99,102,241,0.15)", borderRadius: 99, padding: "1px 7px" }}>
                {effectiveSize}
              </span>
              <button
                onClick={onClearPreview}
                title="Clear preview"
                style={{ marginLeft: "auto", background: "none", border: "none", cursor: "pointer", color: "var(--muted)", display: "flex", alignItems: "center", padding: 2, borderRadius: 4 }}
              >
                <X size={13} />
              </button>
            </div>
            <div style={{ width: SIZE_WIDTH[effectiveSize], minWidth: 180, transition: "width 0.25s ease", borderRadius: 10, overflow: "hidden", border: "1.5px dashed rgba(99,102,241,0.3)" }}>
              {previewWidget.type === "kpi_card" ? (
                <KpiCard title={previewWidget.title} value={previewWidget.kpi_value} format={previewWidget.kpi_format} error={previewWidget.error} icon={previewWidget.icon} />
              ) : previewWidget.type === "data_table" ? (
                <DynamicDataTable title={previewWidget.title} rows={previewWidget.table_data} columns={previewWidget.table_columns} error={previewWidget.error} />
              ) : (
                <DynamicChart title={previewWidget.title} plotly_html={previewWidget.plotly_html} size={previewWidget.size} error={previewWidget.error} />
              )}
            </div>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10, color: "var(--muted)", padding: 40, textAlign: "center" }}>
            <div style={{ width: 48, height: 48, borderRadius: "50%", background: "rgba(99,102,241,0.06)", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--primary)", marginBottom: 4 }}>
              <Eye size={20} />
            </div>
            <div style={{ fontWeight: 600, fontSize: "0.8rem", color: "var(--foreground)" }}>No Active Preview</div>
            <div style={{ fontSize: "0.7rem", maxWidth: 220, lineHeight: 1.4 }}>
              Configure the options on the left and click <strong>Preview</strong> to generate the live widget.
            </div>
          </div>
        )}

      </div>
    </div>
  );
}
