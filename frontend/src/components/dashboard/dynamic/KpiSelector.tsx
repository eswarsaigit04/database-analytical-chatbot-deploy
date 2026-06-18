"use client";
import { useEffect, useRef, useState } from "react";
import { ChevronDown, SlidersHorizontal, Check, X } from "lucide-react";
import type { KpiReview, KpiReviewStatus } from "@/lib/types";
import { KpiReviewPopover } from "./KpiReviewPopover";

interface KpiOption {
  id:    string;
  title: string;
  type?: string;
}

interface KpiSelectorProps {
  kpis:          KpiOption[];
  selectedIds:   Set<string>;
  onChange:      (ids: Set<string>) => void;
  maxSelect?:    number;
  disabled?:     boolean;
  label?:        string;
  headerTitle?:  string;
  reviewMode?:   boolean;
  kpiReviews?:   Record<string, KpiReview>;
  onReviewSave?: (componentId: string, title: string, status: KpiReviewStatus, comment: string) => void;
}

export function KpiSelector({
  kpis,
  selectedIds,
  onChange,
  maxSelect,
  disabled = false,
  label = "KPIs",
  headerTitle = "Configure Dashboard",
  reviewMode = false,
  kpiReviews = {},
  onReviewSave,
}: KpiSelectorProps) {
  const [open,    setOpen]    = useState(false);
  const [popover, setPopover] = useState<{ id: string; rect: DOMRect } | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) { setPopover(null); return; }
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const toggle = (id: string) => {
    const next   = new Set(selectedIds);
    const option = kpis.find(k => k.id === id);
    const isKpi  = option?.type === "kpi_card";

    if (next.has(id)) {
      const selectedOfType = Array.from(next).filter(sid => {
        const opt = kpis.find(k => k.id === sid);
        return isKpi ? opt?.type === "kpi_card" : opt?.type !== "kpi_card";
      });
      if (selectedOfType.length <= 1) return;
      next.delete(id);
    } else {
      if (isKpi && maxSelect !== undefined && maxSelect !== null) {
        const kpiCount = Array.from(next).filter(sid =>
          kpis.find(k => k.id === sid)?.type === "kpi_card"
        ).length;
        if (kpiCount >= maxSelect) return;
      }
      next.add(id);
    }
    onChange(next);
  };

  const openPopover = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
    setPopover(prev => prev?.id === id ? null : { id, rect });
  };

  const renderItem = (item: KpiOption) => {
    const checked    = selectedIds.has(item.id);
    const isKpi      = item.type === "kpi_card";
    const review     = kpiReviews[item.id];
    const status     = review?.status;
    const isAccepted = status === "accepted";
    const isRejected = status === "rejected";

    const selectedKpiCount = Array.from(selectedIds).filter(sid =>
      kpis.find(k => k.id === sid)?.type === "kpi_card"
    ).length;
    const isDisabled =
      isKpi && !checked && maxSelect !== undefined && maxSelect !== null && selectedKpiCount >= maxSelect;

    return (
      <div
        key={item.id}
        style={{
          display: "flex", alignItems: "center", gap: 6,
          padding: "6px 14px",
          background: checked ? "rgba(99,102,241,0.07)" : "transparent",
          opacity: isDisabled ? 0.38 : 1,
          transition: "background 0.1s",
          userSelect: "none",
        }}
      >
        {/* Checkbox */}
        <input
          type="checkbox"
          checked={checked}
          disabled={isDisabled}
          onChange={() => toggle(item.id)}
          style={{
            accentColor: "var(--primary)",
            width: 13, height: 13, flexShrink: 0,
            cursor: isDisabled ? "not-allowed" : "pointer",
          }}
        />

        {/* Title */}
        <span
          onClick={() => !isDisabled && toggle(item.id)}
          style={{
            flex:           1,
            fontSize:       "0.76rem",
            fontWeight:     checked ? 600 : 400,
            color:          isRejected ? "var(--muted)" :
                            checked   ? "var(--primary, #6366f1)" : "var(--foreground)",
            lineHeight:     1.35,
            textDecoration: isRejected ? "line-through" : "none",
            cursor:         isDisabled ? "not-allowed" : "pointer",
          }}
        >
          {item.title}
        </span>

        {/* Review buttons — only in review mode */}
        {reviewMode && !isAccepted && (
          <div style={{ display: "flex", alignItems: "center", gap: 4, flexShrink: 0 }}>

            {/* Accept — only when not yet reviewed */}
            {!isRejected && (
              <button
                title="Accept"
                onMouseDown={e => e.stopPropagation()}
                onClick={e => {
                  e.stopPropagation();
                  onReviewSave?.(item.id, item.title, "accepted", "");
                }}
                style={{
                  width: 20, height: 20,
                  display: "flex", alignItems: "center", justifyContent: "center",
                  borderRadius: 5,
                  border: "1px solid rgba(5,150,105,0.3)",
                  background: "rgba(5,150,105,0.07)",
                  color: "#059669", cursor: "pointer", padding: 0, transition: "all 0.12s",
                }}
              >
                <Check size={11} />
              </button>
            )}

            {/* Reject — always shown when not accepted */}
            <button
              title={isRejected ? "Edit rejection" : "Reject"}
              onMouseDown={e => e.stopPropagation()}
              onClick={e => openPopover(item.id, e)}
              style={{
                width: 20, height: 20,
                display: "flex", alignItems: "center", justifyContent: "center",
                borderRadius: 5,
                border: isRejected ? "1px solid rgba(220,38,38,0.4)" : "1px solid rgba(0,0,0,0.12)",
                background: isRejected ? "rgba(220,38,38,0.1)" : "rgba(0,0,0,0.04)",
                color: isRejected ? "#dc2626" : "var(--muted)",
                cursor: "pointer", padding: 0, transition: "all 0.12s",
              }}
            >
              <X size={11} />
            </button>
          </div>
        )}
      </div>
    );
  };

  const kpiItems   = kpis.filter(k => k.type === "kpi_card");
  const chartItems = kpis.filter(k => k.type !== "kpi_card");
  // Count only IDs that exist in this kpis list — selectedIds may contain IDs from
  // other sets (accepted/removed items) that are no longer in this dropdown
  const visibleSelectedCount = kpis.filter(k => selectedIds.has(k.id)).length;

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <button
        onClick={() => { if (!disabled) setOpen(o => !o); }}
        disabled={disabled}
        style={{
          display: "flex", alignItems: "center", gap: 5,
          fontSize: "0.72rem", fontWeight: 600, color: "var(--foreground)",
          background: open ? "rgba(0,0,0,0.07)" : "rgba(0,0,0,0.04)",
          border: "1px solid rgba(0,0,0,0.09)", borderRadius: 6,
          padding: "5px 10px",
          cursor: disabled ? "not-allowed" : "pointer",
          opacity: disabled ? 0.55 : 1, transition: "background 0.15s",
        }}
      >
        <SlidersHorizontal size={12} />
        {label}
        <span style={{
          fontSize: "0.65rem", fontWeight: 700, color: "var(--primary)",
          background: "rgba(99,102,241,0.12)", borderRadius: 10,
          padding: "1px 6px", minWidth: 30, textAlign: "center",
        }}>
          {visibleSelectedCount}/{kpis.length}
        </span>
        <ChevronDown size={11} style={{ transform: open ? "rotate(180deg)" : "none", transition: "transform 0.15s" }} />
      </button>

      {open && (
        <div style={{
          position: "absolute", top: "calc(100% + 6px)", right: 0,
          minWidth: 280,
          background: "var(--card, #fff)", border: "1px solid rgba(0,0,0,0.1)",
          borderRadius: 10, boxShadow: "0 8px 24px rgba(0,0,0,0.13)",
          zIndex: 50, overflow: "hidden",
        }}>
          {/* Header */}
          <div style={{
            padding: "9px 14px 7px",
            borderBottom: "1px solid rgba(0,0,0,0.06)",
            display: "flex", justifyContent: "space-between", alignItems: "center",
          }}>
            <span style={{
              fontSize: "0.68rem", fontWeight: 700, color: "var(--muted)",
              textTransform: "uppercase", letterSpacing: "0.05em",
            }}>
              {headerTitle}
            </span>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              {reviewMode && (
                <span style={{
                  fontSize: "0.62rem", fontWeight: 700, color: "#d97706",
                  background: "rgba(245,158,11,0.1)", border: "1px solid rgba(245,158,11,0.25)",
                  borderRadius: 99, padding: "1px 6px", whiteSpace: "nowrap",
                }}>
                  Review Mode
                </span>
              )}
              <span style={{ fontSize: "0.68rem", color: "var(--muted)", fontWeight: 500 }}>
                {visibleSelectedCount} of {kpis.length} visible
              </span>
            </div>
          </div>

          {/* List */}
          <div style={{ maxHeight: 340, overflowY: "auto", padding: "4px 0" }}>
            {kpiItems.length > 0 && (
              <div>
                <div style={{
                  padding: "6px 14px 4px",
                  fontSize: "0.64rem", fontWeight: 700, color: "var(--muted)",
                  textTransform: "uppercase", letterSpacing: "0.03em",
                  background: "rgba(0,0,0,0.02)", borderBottom: "1px solid rgba(0,0,0,0.04)",
                }}>
                  KPI Cards {maxSelect !== undefined && maxSelect !== null ? `(Max ${maxSelect})` : ""}
                </div>
                {kpiItems.map(renderItem)}
              </div>
            )}

            {chartItems.length > 0 && (
              <div style={{ marginTop: 6 }}>
                <div style={{
                  padding: "6px 14px 4px",
                  fontSize: "0.64rem", fontWeight: 700, color: "var(--muted)",
                  textTransform: "uppercase", letterSpacing: "0.03em",
                  background: "rgba(0,0,0,0.02)",
                  borderBottom: "1px solid rgba(0,0,0,0.04)",
                  borderTop: "1px solid rgba(0,0,0,0.04)",
                }}>
                  Charts &amp; Tables
                </div>
                {chartItems.map(renderItem)}
              </div>
            )}
          </div>

          {/* Footer */}
          <div style={{
            padding: "8px 14px",
            borderTop: "1px solid rgba(0,0,0,0.05)",
            fontSize: "0.65rem", color: "var(--muted)",
            background: "rgba(0,0,0,0.01)",
          }}>
            {reviewMode
              ? "Accept or reject widgets — rejected ones move to the Rejected tab"
              : "Select widgets to display on the dashboard"}
          </div>
        </div>
      )}

      {/* Reject popover */}
      {popover && reviewMode && (
        <KpiReviewPopover
          componentId={popover.id}
          componentTitle={kpis.find(k => k.id === popover.id)?.title ?? ""}
          currentReview={kpiReviews[popover.id]}
          onReject={comment => onReviewSave?.(popover.id, kpis.find(k => k.id === popover.id)?.title ?? "", "rejected", comment)}
          onClose={() => setPopover(null)}
          anchorRect={popover.rect}
        />
      )}
    </div>
  );
}
