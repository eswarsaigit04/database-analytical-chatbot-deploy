"use client";
import { useEffect, useRef, useState } from "react";
import { ChevronDown, SlidersHorizontal } from "lucide-react";

interface KpiOption {
  id: string;
  title: string;
  type?: string;
}

interface KpiSelectorProps {
  kpis: KpiOption[];
  selectedIds: Set<string>;
  onChange: (ids: Set<string>) => void;
  maxSelect?: number;
  disabled?: boolean;
  label?: string;
  headerTitle?: string;
}

export function KpiSelector({
  kpis,
  selectedIds,
  onChange,
  maxSelect,
  disabled = false,
  label = "KPIs",
  headerTitle = "Configure Dashboard",
}: KpiSelectorProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const toggle = (id: string) => {
    const next = new Set(selectedIds);
    const option = kpis.find(k => k.id === id);
    const isKpi = option?.type === "kpi_card";

    if (next.has(id)) {
      // Find all selected items of this type
      const selectedOfThisType = Array.from(next).filter(sid => {
        const opt = kpis.find(k => k.id === sid);
        return isKpi ? opt?.type === "kpi_card" : opt?.type !== "kpi_card";
      });
      if (selectedOfThisType.length <= 1) return; // Keep at least 1 selected
      next.delete(id);
    } else {
      if (isKpi && maxSelect !== undefined && maxSelect !== null) {
        const kpiCount = Array.from(next).filter(sid => 
          kpis.find(k => k.id === sid)?.type === "kpi_card"
        ).length;
        if (kpiCount >= maxSelect) return; // Cap KPIs at maxSelect
      }
      next.add(id);
    }
    onChange(next);
  };

  const kpiItems = kpis.filter(k => k.type === "kpi_card");
  const chartItems = kpis.filter(k => k.type !== "kpi_card");

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <button
        onClick={() => { if (!disabled) setOpen(o => !o); }}
        disabled={disabled}
        style={{
          display: "flex",
          alignItems: "center",
          gap: 5,
          fontSize: "0.72rem",
          fontWeight: 600,
          color: "var(--foreground)",
          background: open ? "rgba(0,0,0,0.07)" : "rgba(0,0,0,0.04)",
          border: "1px solid rgba(0,0,0,0.09)",
          borderRadius: 6,
          padding: "5px 10px",
          cursor: disabled ? "not-allowed" : "pointer",
          opacity: disabled ? 0.55 : 1,
          transition: "background 0.15s",
        }}
      >
        <SlidersHorizontal size={12} />
        {label}
        <span
          style={{
            fontSize: "0.65rem",
            fontWeight: 700,
            color: "var(--primary)",
            background: "rgba(99,102,241,0.12)",
            borderRadius: 10,
            padding: "1px 6px",
            minWidth: 30,
            textAlign: "center",
          }}
        >
          {selectedIds.size}/{kpis.length}
        </span>
        <ChevronDown
          size={11}
          style={{
            transform: open ? "rotate(180deg)" : "none",
            transition: "transform 0.15s",
          }}
        />
      </button>

      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 6px)",
            right: 0,
            minWidth: 260,
            background: "var(--card, #fff)",
            border: "1px solid rgba(0,0,0,0.1)",
            borderRadius: 10,
            boxShadow: "0 8px 24px rgba(0,0,0,0.13)",
            zIndex: 50,
            overflow: "hidden",
          }}
        >
          {/* Header */}
          <div
            style={{
              padding: "9px 14px 7px",
              borderBottom: "1px solid rgba(0,0,0,0.06)",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <span
              style={{
                fontSize: "0.68rem",
                fontWeight: 700,
                color: "var(--muted)",
                textTransform: "uppercase",
                letterSpacing: "0.05em",
              }}
            >
              {headerTitle}
            </span>
            <span style={{ fontSize: "0.68rem", color: "var(--muted)", fontWeight: 500 }}>
              {selectedIds.size} of {kpis.length} visible
            </span>
          </div>

          {/* List content */}
          <div style={{ maxHeight: 320, overflowY: "auto", padding: "4px 0" }}>
            {/* KPI Group */}
            {kpiItems.length > 0 && (
              <div>
                <div style={{
                  padding: "6px 14px 4px",
                  fontSize: "0.64rem",
                  fontWeight: 700,
                  color: "var(--muted)",
                  textTransform: "uppercase",
                  letterSpacing: "0.03em",
                  background: "rgba(0,0,0,0.02)",
                  borderBottom: "1px solid rgba(0,0,0,0.04)",
                }}>
                  KPI Cards {maxSelect !== undefined && maxSelect !== null ? `(Max ${maxSelect})` : ""}
                </div>
                {kpiItems.map(kpi => {
                  const checked = selectedIds.has(kpi.id);
                  const selectedKpiCount = Array.from(selectedIds).filter(sid => 
                    kpis.find(k => k.id === sid)?.type === "kpi_card"
                  ).length;
                  const isDisabled = !checked && maxSelect !== undefined && maxSelect !== null && selectedKpiCount >= maxSelect;
                  
                  return (
                    <label
                      key={kpi.id}
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: 9,
                        padding: "7px 14px",
                        cursor: isDisabled ? "not-allowed" : "pointer",
                        opacity: isDisabled ? 0.38 : 1,
                        background: checked ? "rgba(99,102,241,0.07)" : "transparent",
                        transition: "background 0.1s",
                        userSelect: "none",
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={isDisabled}
                        onChange={() => toggle(kpi.id)}
                        style={{
                          accentColor: "var(--primary)",
                          width: 13,
                          height: 13,
                          flexShrink: 0,
                          cursor: isDisabled ? "not-allowed" : "pointer",
                        }}
                      />
                      <span style={{
                        fontSize: "0.76rem",
                        fontWeight: checked ? 600 : 400,
                        color: checked ? "var(--primary, #6366f1)" : "var(--foreground)",
                        lineHeight: 1.35,
                      }}>
                        {kpi.title}
                      </span>
                    </label>
                  );
                })}
              </div>
            )}

            {/* Charts Group */}
            {chartItems.length > 0 && (
              <div style={{ marginTop: 6 }}>
                <div style={{
                  padding: "6px 14px 4px",
                  fontSize: "0.64rem",
                  fontWeight: 700,
                  color: "var(--muted)",
                  textTransform: "uppercase",
                  letterSpacing: "0.03em",
                  background: "rgba(0,0,0,0.02)",
                  borderBottom: "1px solid rgba(0,0,0,0.04)",
                  borderTop: "1px solid rgba(0,0,0,0.04)",
                }}>
                  Charts &amp; Tables
                </div>
                {chartItems.map(chart => {
                  const checked = selectedIds.has(chart.id);
                  return (
                    <label
                      key={chart.id}
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: 9,
                        padding: "7px 14px",
                        cursor: "pointer",
                        background: checked ? "rgba(99,102,241,0.07)" : "transparent",
                        transition: "background 0.1s",
                        userSelect: "none",
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggle(chart.id)}
                        style={{
                          accentColor: "var(--primary)",
                          width: 13,
                          height: 13,
                          flexShrink: 0,
                          cursor: "pointer",
                        }}
                      />
                      <span style={{
                        fontSize: "0.76rem",
                        fontWeight: checked ? 600 : 400,
                        color: checked ? "var(--primary, #6366f1)" : "var(--foreground)",
                        lineHeight: 1.35,
                      }}>
                        {chart.title}
                      </span>
                    </label>
                  );
                })}
              </div>
            )}
          </div>

          {/* Footer */}
          <div
            style={{
              padding: "8px 14px",
              borderTop: "1px solid rgba(0,0,0,0.05)",
              fontSize: "0.65rem",
              color: "var(--muted)",
              background: "rgba(0,0,0,0.01)",
            }}
          >
            Select widgets to display on the dashboard
          </div>
        </div>
      )}
    </div>
  );
}
