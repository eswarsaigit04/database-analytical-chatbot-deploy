"use client";
import React, { useState } from "react";
import { X, Settings, XCircle } from "lucide-react";
import type { DashboardComponentResult, DashboardComponentType, DashboardComponentSize, KpiReview } from "@/lib/types";
import { RejectedKpiTab } from "../dynamic/RejectedKpiTab";
import { previewChart } from "@/lib/api/dashboard";
import { useApp } from "@/context/AppContext";
import { useWidgetBuilder } from "./useWidgetBuilder";
import { BuilderPanel } from "./BuilderPanel";
import { WidgetList } from "./WidgetList";
import { PreviewPanel } from "./PreviewPanel";

interface CustomizeKpiModalProps {
  components:          DashboardComponentResult[];
  selectedIds:         Set<string>;
  dbId:                string;
  dbType:              string;
  schemaName:          string;
  onClose:             () => void;
  onSave:              (selectedIds: Set<string>, updatedComponents: DashboardComponentResult[]) => void;
  // Called immediately when Create is clicked — syncs the new widget to the
  // main dashboard list without closing the modal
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
  const { orgId } = useApp();

  const [activeTab, setActiveTab] = useState<"customize" | "rejected">("customize");
  const [localComponents, setLocalComponents] = useState<DashboardComponentResult[]>(() => components.map(c => ({ ...c })));
  const [localSelectedIds, setLocalSelectedIds] = useState<Set<string>>(() => new Set(selectedIds));
  const [editingId, setEditingId] = useState<string | null>(null);
  const [runningQueries, setRunningQueries] = useState<Record<string, boolean>>({});
  // IDs saved via the builder Save button — kept in localComponents/localSelectedIds for
  // correct modal-close sync, but filtered from the preview panel so the panel stays clean
  const [justSavedIds, setJustSavedIds] = useState<Set<string>>(new Set());

  const builder = useWidgetBuilder({
    dbId, dbType, schemaName,
    onWidgetCreated: (widget) => {
      // Track the saved ID so we can hide it from the preview panel
      setJustSavedIds(prev => { const next = new Set(prev); next.add(widget.id); return next; });
      // Keep localComponents + localSelectedIds in sync so modal-close doesn't wipe the widget
      setLocalComponents(prev => [...prev, widget]);
      setLocalSelectedIds(prev => { const next = new Set(prev); next.add(widget.id); return next; });
      // Add to main dashboard immediately
      onWidgetAdded?.(widget);
    },
  });

  const toggleSelect = (id: string) => {
    setLocalSelectedIds(prev => {
      const next = new Set(prev);
      if (next.has(id)) {
        if (next.size <= 1) return prev;
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const handleTitleChange  = (id: string, v: string) => setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, title: v } : c));
  const handleTypeChange   = (id: string, t: DashboardComponentType) => setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, type: t } : c));
  const handleSizeChange   = (id: string, s: DashboardComponentSize) => setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, size: s } : c));
  const handleSqlChange    = (id: string, sql: string) => setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, _sql: sql } : c));
  const handleFormatChange = (id: string, fmt: "number" | "currency" | "percent" | "decimal") => setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, kpi_format: fmt } : c));
  const handleIconChange   = (id: string, icon: string) => setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, icon } : c));

  const handleDeleteWidget = (id: string) => {
    setLocalComponents(prev => prev.filter(c => c.id !== id));
    setLocalSelectedIds(prev => { const next = new Set(prev); next.delete(id); return next; });
    if (editingId === id) setEditingId(null);
  };

  const runQueryPreview = async (id: string) => {
    const comp = localComponents.find(c => c.id === id);
    if (!comp) return;
    setRunningQueries(prev => ({ ...prev, [id]: true }));
    try {
      const res = await previewChart({ db_id: dbId, db_type: dbType, schema_name: schemaName, component: comp, type: comp.type });
      if (res.success && res.component) {
        setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, kpi_value: res.component?.kpi_value, kpi_format: res.component?.kpi_format, plotly_html: res.component?.plotly_html, table_data: res.component?.table_data, table_columns: res.component?.table_columns, error: null } : c));
      } else {
        setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, error: res.message || "Failed to execute query." } : c));
      }
    } catch (err) {
      setLocalComponents(prev => prev.map(c => c.id === id ? { ...c, error: String(err) } : c));
    } finally {
      setRunningQueries(prev => ({ ...prev, [id]: false }));
    }
  };

  const selectedKpis = localComponents.filter(c => c.type === "kpi_card" && localSelectedIds.has(c.id) && c.id.startsWith("custom_") && !justSavedIds.has(c.id));
  const selectedChartsAndTables = localComponents.filter(c => c.type !== "kpi_card" && localSelectedIds.has(c.id) && c.id.startsWith("custom_") && !justSavedIds.has(c.id));

  return (
    <div
      onClick={() => { onSave(localSelectedIds, localComponents); onClose(); }}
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
            {/* Tabs */}
            <div style={{ display: "flex", gap: 0 }}>
              {(["customize", "rejected"] as const).map(tab => {
                const rejectedCount = localComponents.filter(c => kpiReviews[c.id]?.status === "rejected").length;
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
            <button onClick={() => { onSave(localSelectedIds, localComponents); onClose(); }} style={{ background: "rgba(0,0,0,0.05)", border: "none", borderRadius: "50%", width: 28, height: 28, cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--muted)", transition: "background 0.15s" }}>
              <X size={14} />
            </button>
          </div>
        </div>

        {/* Rejected tab body */}
        {activeTab === "rejected" && (
          <div style={{ flex: 1, display: "flex", overflow: "hidden", minHeight: 0 }}>
            <RejectedKpiTab components={localComponents} kpiReviews={kpiReviews} onRestore={onRestoreKpi ?? (() => {})} />
          </div>
        )}

        {/* Customize tab body */}
        {activeTab === "customize" && (
          <div style={{ flex: 1, display: "flex", overflow: "hidden", minHeight: 0 }}>
            {/* Left panel */}
            <div style={{ width: 380, flexShrink: 0, borderRight: "1px solid rgba(0,0,0,0.08)", background: "#f8f9fb", display: "flex", flexDirection: "column", overflowY: "auto", padding: "16px", gap: 16 }}>
              <BuilderPanel {...builder} />
              <WidgetList
                localComponents={localComponents}
                localSelectedIds={localSelectedIds}
                editingId={editingId}
                runningQueries={runningQueries}
                onToggleSelect={toggleSelect}
                onSetEditingId={setEditingId}
                onTitleChange={handleTitleChange}
                onTypeChange={handleTypeChange}
                onSizeChange={handleSizeChange}
                onSqlChange={handleSqlChange}
                onFormatChange={handleFormatChange}
                onIconChange={handleIconChange}
                onRunQuery={runQueryPreview}
                onDelete={handleDeleteWidget}
              />
            </div>

            {/* Right panel */}
            <PreviewPanel selectedKpis={selectedKpis} selectedChartsAndTables={selectedChartsAndTables} previewWidget={builder.previewWidget} onClearPreview={builder.clearPreview} />
          </div>
        )}

      </div>
    </div>
  );
}
