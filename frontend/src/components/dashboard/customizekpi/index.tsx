"use client";
import React, { useState } from "react";
import { X, Settings, XCircle } from "lucide-react";
import type { DashboardComponentResult, KpiReview } from "@/lib/types";
import { RejectedKpiTab } from "../dynamic/RejectedKpiTab";
import { useWidgetBuilder } from "./useWidgetBuilder";
import { BuilderPanel } from "./BuilderPanel";
import { PreviewPanel } from "./PreviewPanel";

interface CustomizeKpiModalProps {
  components:          DashboardComponentResult[];
  selectedIds:         Set<string>;
  dbId:                string;
  dbType:              string;
  schemaName:          string;
  onClose:             () => void;
  onSave:              (selectedIds: Set<string>, updatedComponents: DashboardComponentResult[]) => void;
  onWidgetAdded?:      (widget: DashboardComponentResult) => void;
  reviewMode?:         boolean;
  kpiReviews?:         Record<string, KpiReview>;
  onRestoreKpi?:       (componentId: string) => void;
  onToggleReviewMode?: () => void;
}

export function CustomizeKpiModal({
  components, selectedIds, dbId, dbType, schemaName,
  onClose, onSave, onWidgetAdded,
  reviewMode = false, kpiReviews = {}, onRestoreKpi, onToggleReviewMode,
}: CustomizeKpiModalProps) {
  const [activeTab, setActiveTab] = useState<"customize" | "rejected">("customize");

  const builder = useWidgetBuilder({
    dbId, dbType, schemaName,
    onWidgetCreated: (widget) => {
      onWidgetAdded?.(widget);
    },
  });

  const handleClose = () => {
    // Pass original props back — handleSaveCustomization merge logic preserves any
    // custom widgets already added to the dashboard via handleWidgetAdded
    onSave(selectedIds, components);
    onClose();
  };

  const rejectedCount = components.filter(c => kpiReviews[c.id]?.status === "rejected").length;

  return (
    <div
      onClick={handleClose}
      style={{ position: "fixed", top: 0, left: 0, right: 0, bottom: 0, background: "rgba(15,23,42,0.55)", backdropFilter: "blur(6px)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 1000, animation: "fadeIn 0.2s ease-out" }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{ background: "var(--card-bg, #ffffff)", border: "1px solid rgba(0,0,0,0.08)", borderRadius: 18, boxShadow: "0 24px 64px -8px rgba(0,0,0,0.22), 0 8px 24px -4px rgba(0,0,0,0.08)", width: "94%", maxWidth: 1200, height: "88vh", display: "flex", flexDirection: "column", overflow: "hidden", animation: "modalSlideIn 0.28s cubic-bezier(0.16,1,0.3,1)" }}
      >
        {/* Header */}
        <div style={{ padding: "14px 20px 0", borderBottom: "1px solid rgba(0,0,0,0.06)", display: "flex", justifyContent: "space-between", alignItems: "flex-end", flexShrink: 0 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <span style={{ fontSize: "0.95rem", fontWeight: 700, color: "var(--foreground)" }}>
              Configure &amp; Customize Dashboard Widgets
            </span>
            <div style={{ display: "flex", gap: 0 }}>
              {(["customize", "rejected"] as const).map(tab => {
                const isActive = activeTab === tab;
                return (
                  <button
                    key={tab}
                    onClick={() => setActiveTab(tab)}
                    style={{ fontSize: "0.74rem", fontWeight: 600, padding: "6px 14px", border: "none", borderBottom: isActive ? "2px solid var(--primary)" : "2px solid transparent", background: "transparent", color: isActive ? "var(--primary)" : "var(--muted)", cursor: "pointer", transition: "all 0.15s", display: "flex", alignItems: "center", gap: 5 }}
                  >
                    {tab === "customize" ? (
                      <><Settings size={12} /> Customize</>
                    ) : (
                      <>
                        <XCircle size={12} />
                        Rejected
                        {rejectedCount > 0 && (
                          <span style={{ fontSize: "0.6rem", fontWeight: 700, background: isActive ? "rgba(220,38,38,0.12)" : "rgba(0,0,0,0.07)", color: isActive ? "#dc2626" : "var(--muted)", borderRadius: 99, padding: "1px 5px" }}>
                            {rejectedCount}
                          </span>
                        )}
                      </>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
            {onToggleReviewMode && (
              <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                <span style={{ fontSize: "0.72rem", fontWeight: 600, color: reviewMode ? "#d97706" : "var(--muted)", transition: "color 0.15s" }}>Review Mode</span>
                <div
                  onClick={onToggleReviewMode}
                  title={reviewMode ? "Turn off review mode" : "Turn on review mode"}
                  style={{ width: 34, height: 18, borderRadius: 99, cursor: "pointer", background: reviewMode ? "#f59e0b" : "rgba(0,0,0,0.15)", position: "relative", flexShrink: 0, transition: "background 0.2s" }}
                >
                  <span style={{ position: "absolute", top: 2, left: reviewMode ? 18 : 2, width: 14, height: 14, borderRadius: "50%", background: "#fff", boxShadow: "0 1px 3px rgba(0,0,0,0.2)", transition: "left 0.2s" }} />
                </div>
              </div>
            )}
            <button onClick={handleClose} style={{ background: "rgba(0,0,0,0.05)", border: "none", borderRadius: "50%", width: 28, height: 28, cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--muted)", transition: "background 0.15s" }}>
              <X size={14} />
            </button>
          </div>
        </div>

        {/* Rejected tab */}
        {activeTab === "rejected" && (
          <div style={{ flex: 1, display: "flex", overflow: "hidden", minHeight: 0 }}>
            <RejectedKpiTab components={components} kpiReviews={kpiReviews} onRestore={onRestoreKpi ?? (() => {})} />
          </div>
        )}

        {/* Customize tab */}
        {activeTab === "customize" && (
          <div style={{ flex: 1, display: "flex", overflow: "hidden", minHeight: 0 }}>
            {/* Left panel — builder only */}
            <div style={{ width: 400, flexShrink: 0, borderRight: "1px solid rgba(0,0,0,0.08)", background: "#f8f9fb", display: "flex", flexDirection: "column", overflowY: "auto", padding: "16px" }}>
              <BuilderPanel {...builder} />
            </div>

            {/* Right panel — live preview */}
            <PreviewPanel
              previewWidget={builder.previewWidget}
              onClearPreview={builder.clearPreview}
              shortlistedCharts={builder.shortlistedCharts}
              selectedChartConfig={builder.selectedChartConfig}
              applyChartConfig={builder.applyChartConfig}
            />
          </div>
        )}
      </div>
    </div>
  );
}
