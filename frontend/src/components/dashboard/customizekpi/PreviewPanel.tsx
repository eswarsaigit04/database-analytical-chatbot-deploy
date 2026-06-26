"use client";
import React from "react";
import { X } from "lucide-react";
import type { DashboardComponentResult } from "@/lib/types";
import { KpiCard } from "../dynamic/KpiCard";
import { DynamicChart } from "../dynamic/DynamicChart";
import { DynamicDataTable } from "../dynamic/DynamicDataTable";

interface Props {
  selectedKpis: DashboardComponentResult[];
  selectedChartsAndTables: DashboardComponentResult[];
  previewWidget?: DashboardComponentResult | null;
  onClearPreview?: () => void;
}

export function PreviewPanel({ selectedKpis, selectedChartsAndTables, previewWidget, onClearPreview }: Props) {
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
        <span style={{ fontSize: "0.65rem", textTransform: "none", color: "var(--primary)" }}>
          {selectedKpis.length + selectedChartsAndTables.length} widgets active
        </span>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>

        {/* Builder preview slot — always overwrites when Preview is clicked */}
        {previewWidget && (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
              <span style={{ fontSize: "0.65rem", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.06em", color: "var(--primary)" }}>Builder Preview</span>
              <span style={{ fontSize: "0.6rem", color: "var(--muted)", background: "rgba(99,102,241,0.08)", border: "1px solid rgba(99,102,241,0.15)", borderRadius: 99, padding: "1px 7px" }}>
                not saved yet
              </span>
              <button
                onClick={onClearPreview}
                title="Clear preview"
                style={{ marginLeft: "auto", background: "none", border: "none", cursor: "pointer", color: "var(--muted)", display: "flex", alignItems: "center", padding: 2, borderRadius: 4 }}
              >
                <X size={13} />
              </button>
            </div>
            <div style={{ borderRadius: 10, overflow: "hidden", border: "1.5px dashed rgba(99,102,241,0.3)" }}>
              {previewWidget.type === "kpi_card" ? (
                <KpiCard title={previewWidget.title} value={previewWidget.kpi_value} format={previewWidget.kpi_format} error={previewWidget.error} icon={previewWidget.icon} />
              ) : previewWidget.type === "data_table" ? (
                <DynamicDataTable title={previewWidget.title} rows={previewWidget.table_data} columns={previewWidget.table_columns} error={previewWidget.error} />
              ) : (
                <DynamicChart title={previewWidget.title} plotly_html={previewWidget.plotly_html} size={previewWidget.size} error={previewWidget.error} />
              )}
            </div>
          </div>
        )}

        {selectedKpis.length > 0 && (
          <div style={{ display: "grid", gridTemplateColumns: `repeat(${Math.min(selectedKpis.length, 4)}, 1fr)`, gap: 12 }}>
            {selectedKpis.map(comp => (
              <KpiCard key={comp.id} title={comp.title} value={comp.kpi_value} format={comp.kpi_format} error={comp.error} icon={comp.icon} />
            ))}
          </div>
        )}

        {selectedChartsAndTables.length > 0 && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: 12, alignItems: "stretch" }}>
            {selectedChartsAndTables.map(comp => (
              <div key={comp.id} style={{ gridColumn: comp.size === "large" ? "span 2" : "span 1", minHeight: 300, display: "flex", flexDirection: "column" }}>
                {comp.type === "data_table" ? (
                  <DynamicDataTable title={comp.title} rows={comp.table_data} columns={comp.table_columns} error={comp.error} />
                ) : (
                  <DynamicChart title={comp.title} plotly_html={comp.plotly_html} size={comp.size} error={comp.error} />
                )}
              </div>
            ))}
          </div>
        )}

      </div>
    </div>
  );
}
