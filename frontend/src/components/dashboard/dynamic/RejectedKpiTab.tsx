"use client";
import { useState } from "react";
import { RotateCcw, MessageSquare, BarChart2, CreditCard, Table, MousePointerClick } from "lucide-react";
import type { DashboardComponentResult, KpiReview } from "@/lib/types";
import { KpiCard } from "./KpiCard";
import { DynamicChart } from "./DynamicChart";
import { DynamicDataTable } from "./DynamicDataTable";

interface RejectedKpiTabProps {
  components:  DashboardComponentResult[];
  kpiReviews:  Record<string, KpiReview>;
  onRestore:   (componentId: string) => void;
}

function typeIcon(type: string) {
  if (type === "kpi_card")   return <CreditCard size={12} />;
  if (type === "data_table") return <Table size={12} />;
  return <BarChart2 size={12} />;
}

function typeLabel(type: string) {
  return type.replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
}

function formatDate(iso: string | null) {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString(undefined, {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

export function RejectedKpiTab({ components, kpiReviews, onRestore }: RejectedKpiTabProps) {
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const rejectedIds = new Set(
    Object.values(kpiReviews)
      .filter(r => r.status === "rejected")
      .map(r => r.component_id),
  );

  const rejectedComponents = components.filter(c => rejectedIds.has(c.id));
  const selectedComp = rejectedComponents.find(c => c.id === selectedId) ?? null;

  // ── Left panel ──────────────────────────────────────────────────────────────

  const renderLeftPanel = () => (
    <div style={{
      width: 300, flexShrink: 0,
      borderRight: "1px solid rgba(0,0,0,0.07)",
      background: "#f8f9fb",
      display: "flex", flexDirection: "column",
      overflowY: "auto",
    }}>
      {/* Header */}
      <div style={{
        padding: "12px 16px 10px",
        borderBottom: "1px solid rgba(0,0,0,0.06)",
        fontSize: "0.65rem", fontWeight: 700, color: "var(--muted)",
        textTransform: "uppercase", letterSpacing: "0.05em",
        flexShrink: 0,
      }}>
        {rejectedComponents.length} Rejected KPI{rejectedComponents.length !== 1 ? "s" : ""}
      </div>

      {/* Empty state */}
      {rejectedComponents.length === 0 && (
        <div style={{
          flex: 1, display: "flex", flexDirection: "column",
          alignItems: "center", justifyContent: "center",
          gap: 8, padding: "32px 20px", textAlign: "center",
        }}>
          <RotateCcw size={20} color="#059669" style={{ opacity: 0.5 }} />
          <p style={{ fontSize: "0.76rem", color: "var(--muted)", margin: 0, lineHeight: 1.5 }}>
            No rejected KPIs yet.
          </p>
        </div>
      )}

      {/* List */}
      <div style={{ flex: 1, padding: "6px 0" }}>
        {rejectedComponents.map(comp => {
          const review    = kpiReviews[comp.id];
          const isSelected = comp.id === selectedId;

          return (
            <div
              key={comp.id}
              onClick={() => setSelectedId(comp.id === selectedId ? null : comp.id)}
              style={{
                padding: "9px 14px",
                cursor: "pointer",
                background: isSelected ? "rgba(220,38,38,0.06)" : "transparent",
                borderLeft: isSelected ? "3px solid #dc2626" : "3px solid transparent",
                transition: "all 0.12s",
              }}
              onMouseEnter={e => {
                if (!isSelected) (e.currentTarget as HTMLDivElement).style.background = "rgba(0,0,0,0.03)";
              }}
              onMouseLeave={e => {
                if (!isSelected) (e.currentTarget as HTMLDivElement).style.background = "transparent";
              }}
            >
              {/* Title row */}
              <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                <div style={{
                  width: 24, height: 24, borderRadius: 6, flexShrink: 0,
                  background: "rgba(220,38,38,0.09)",
                  display: "flex", alignItems: "center", justifyContent: "center",
                  color: "#dc2626",
                }}>
                  {typeIcon(comp.type)}
                </div>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{
                    fontSize: "0.76rem", fontWeight: 600,
                    color: "var(--foreground)",
                    whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis",
                  }}>
                    {comp.title}
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 5, marginTop: 1 }}>
                    <span style={{
                      fontSize: "0.6rem", color: "var(--muted)",
                      background: "rgba(0,0,0,0.05)", borderRadius: 3, padding: "1px 4px",
                    }}>
                      {typeLabel(comp.type)}
                    </span>
                    {review?.reviewed_at && (
                      <span style={{ fontSize: "0.6rem", color: "var(--muted)" }}>
                        {formatDate(review.reviewed_at)}
                      </span>
                    )}
                  </div>
                </div>
              </div>

              {/* Comment */}
              {review?.comment && (
                <div style={{
                  display: "flex", alignItems: "flex-start", gap: 4,
                  marginTop: 6, padding: "3px 6px",
                  fontSize: "0.68rem", color: "#92400e",
                  background: "rgba(245,158,11,0.07)",
                  border: "1px solid rgba(245,158,11,0.18)",
                  borderRadius: 5, lineHeight: 1.4,
                }}>
                  <MessageSquare size={9} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{review.comment}</span>
                </div>
              )}

              {/* Restore */}
              <div style={{ marginTop: 7, display: "flex", justifyContent: "flex-end" }}>
                <button
                  onClick={e => { e.stopPropagation(); onRestore(comp.id); }}
                  style={{
                    display: "flex", alignItems: "center", gap: 4,
                    fontSize: "0.65rem", fontWeight: 700,
                    padding: "3px 8px", borderRadius: 5,
                    border: "1px solid rgba(99,102,241,0.25)",
                    background: "rgba(99,102,241,0.07)",
                    color: "var(--primary)", cursor: "pointer",
                  }}
                >
                  <RotateCcw size={10} />
                  Restore
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );

  // ── Right panel — preview ────────────────────────────────────────────────────

  const renderRightPanel = () => {
    if (!selectedComp) {
      return (
        <div style={{
          flex: 1, display: "flex", flexDirection: "column",
          alignItems: "center", justifyContent: "center",
          gap: 10, color: "var(--muted)", padding: 32,
        }}>
          <MousePointerClick size={28} style={{ opacity: 0.35 }} />
          <p style={{ fontSize: "0.8rem", margin: 0, fontWeight: 500 }}>
            Click a rejected KPI to preview it
          </p>
        </div>
      );
    }

    return (
      <div style={{
        flex: 1, display: "flex", flexDirection: "column",
        overflow: "hidden", padding: "20px 24px", gap: 14,
      }}>
        {/* Preview title */}
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
          <span style={{ fontSize: "0.88rem", fontWeight: 700, color: "var(--foreground)" }}>
            {selectedComp.title}
          </span>
          <span style={{
            fontSize: "0.62rem", fontWeight: 700,
            color: "#dc2626", background: "rgba(220,38,38,0.08)",
            border: "1px solid rgba(220,38,38,0.2)",
            borderRadius: 99, padding: "1px 7px",
          }}>
            Rejected
          </span>
        </div>

        {/* Preview content */}
        <div style={{ flex: 1, overflow: "hidden", minHeight: 0 }}>
          {selectedComp.type === "kpi_card" ? (
            <div style={{ maxWidth: 280 }}>
              <KpiCard
                title={selectedComp.title}
                value={selectedComp.kpi_value}
                format={selectedComp.kpi_format}
                error={selectedComp.error}
                icon={selectedComp.icon}
              />
            </div>
          ) : selectedComp.type === "data_table" ? (
            <DynamicDataTable
              title={selectedComp.title}
              rows={selectedComp.table_data}
              columns={selectedComp.table_columns}
              error={selectedComp.error}
            />
          ) : selectedComp.plotly_html ? (
            <div style={{ height: "100%", minHeight: 320 }}>
              <DynamicChart
                title={selectedComp.title}
                plotly_html={selectedComp.plotly_html}
                size={selectedComp.size}
                error={selectedComp.error}
              />
            </div>
          ) : (
            <div style={{
              display: "flex", alignItems: "center", justifyContent: "center",
              height: "100%", color: "var(--muted)", fontSize: "0.8rem",
            }}>
              No preview available
            </div>
          )}
        </div>

        {/* Restore from preview */}
        <div style={{ flexShrink: 0, display: "flex", justifyContent: "flex-end" }}>
          <button
            onClick={() => { onRestore(selectedComp.id); setSelectedId(null); }}
            style={{
              display: "flex", alignItems: "center", gap: 5,
              fontSize: "0.74rem", fontWeight: 700,
              padding: "6px 14px", borderRadius: 7,
              border: "none",
              background: "var(--primary, #6366f1)", color: "#fff",
              cursor: "pointer",
            }}
          >
            <RotateCcw size={12} />
            Restore to Dashboard
          </button>
        </div>
      </div>
    );
  };

  return (
    <>
      {renderLeftPanel()}
      {renderRightPanel()}
    </>
  );
}
