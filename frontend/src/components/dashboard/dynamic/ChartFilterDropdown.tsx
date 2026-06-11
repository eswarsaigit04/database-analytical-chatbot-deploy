"use client";
import { useEffect, useRef, useState } from "react";
import { Settings2 } from "lucide-react";
import type { ComponentFilter, ChartFilterState, Granularity } from "@/lib/types";

// ── Granularity options ────────────────────────────────────────────────────────
const GRAN_OPTIONS: { value: Granularity; label: string }[] = [
  { value: "day",     label: "Daily"     },
  { value: "week",    label: "Weekly"    },
  { value: "month",   label: "Monthly"   },
  { value: "quarter", label: "Quarterly" },
  { value: "year",    label: "Yearly"    },
];

// ── Bin count options ──────────────────────────────────────────────────────────
const BIN_OPTIONS = [10, 20, 30, 50, 100];

// ── Top-N presets ──────────────────────────────────────────────────────────────
const TOP_N_PRESETS = [5, 10, 20, 50];

interface ChartFilterDropdownProps {
  filter:        ComponentFilter;
  filterState:   ChartFilterState;
  onFilterChange: (next: ChartFilterState) => void;
  allCategories?: string[];  // from table_data — needed for top_n and category
  isUpdating?:   boolean;
}

export function ChartFilterDropdown({
  filter,
  filterState,
  onFilterChange,
  allCategories = [],
  isUpdating = false,
}: ChartFilterDropdownProps) {
  const [open, setOpen]   = useState(false);
  const ref               = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", down);
    return () => document.removeEventListener("mousedown", down);
  }, [open]);

  if (filter.type === "none") return null;

  // ── Active indicator badge ────────────────────────────────────────────────
  const isActive = (() => {
    if (filter.type === "granularity")
      return filterState.granularity !== (filter.default_granularity ?? "month");
    if (filter.type === "top_n" || filter.type === "category")
      return filterState.selectedCategories !== null && filterState.selectedCategories !== undefined;
    if (filter.type === "bins")
      return filterState.bins !== undefined && filterState.bins !== (filter.default_bins ?? 20);
    return false;
  })();

  // ── Shared pill button style ───────────────────────────────────────────────
  const pill = (active: boolean, disabled = false) => ({
    fontSize: "0.67rem",
    fontWeight: active ? 700 : 500,
    color: active ? "var(--primary)" : "var(--muted)",
    background: active ? "var(--primary-bg, rgba(99,102,241,0.1))" : "rgba(0,0,0,0.04)",
    border: active ? "1px solid rgba(99,102,241,0.25)" : "1px solid transparent",
    borderRadius: 5,
    padding: "3px 9px",
    cursor: disabled ? "not-allowed" : "pointer",
    opacity: disabled ? 0.45 : 1,
    transition: "all 0.12s",
    whiteSpace: "nowrap" as const,
  });

  // ── Section label ──────────────────────────────────────────────────────────
  const SectionLabel = ({ children }: { children: React.ReactNode }) => (
    <div style={{
      padding: "6px 12px 4px",
      fontSize: "0.62rem", fontWeight: 700,
      color: "var(--muted)", textTransform: "uppercase" as const, letterSpacing: "0.05em",
      background: "rgba(0,0,0,0.02)",
      borderBottom: "1px solid rgba(0,0,0,0.04)",
    }}>
      {children}
    </div>
  );

  // ── TOP_N state helpers ────────────────────────────────────────────────────
  const currentTopN   = filterState.topN ?? filter.default_n ?? 10;
  const activeSet     = filterState.selectedCategories ?? new Set(allCategories);
  const allSelected   = filterState.selectedCategories === null || filterState.selectedCategories === undefined;

  const applyTopN = (n: number) => {
    const selected = new Set(allCategories.slice(0, n));
    onFilterChange({ ...filterState, topN: n, selectedCategories: selected });
  };

  const toggleCategory = (cat: string) => {
    const next = new Set(activeSet);
    if (next.has(cat)) {
      if (next.size <= 1) return;
      next.delete(cat);
    } else {
      next.add(cat);
    }
    const isAll = next.size === allCategories.length;
    onFilterChange({ ...filterState, selectedCategories: isAll ? null : next, topN: undefined });
  };

  const resetCategories = () =>
    onFilterChange({ ...filterState, selectedCategories: null, topN: filter.default_n ?? 10 });

  // ── Render content by filter type ─────────────────────────────────────────
  const renderContent = () => {
    switch (filter.type) {

      case "granularity": {
        // Use LLM-provided options or fall back to all
        const opts = (filter.options as string[]) ?? GRAN_OPTIONS.map(o => o.value);
        const granLabels: Record<string, string> = {
          day: "Daily", week: "Weekly", month: "Monthly", quarter: "Quarterly", year: "Yearly"
        };
        return (
          <>
            <SectionLabel>Granularity</SectionLabel>
            <div style={{ display: "flex", flexWrap: "wrap" as const, gap: 4, padding: "8px 12px" }}>
              {opts.map((val: string) => (
                <button
                  key={val}
                  style={pill(filterState.granularity === val, isUpdating)}
                  disabled={isUpdating}
                  onClick={() => { onFilterChange({ ...filterState, granularity: val as any }); setOpen(false); }}
                >
                  {granLabels[val] || val}
                </button>
              ))}
            </div>
          </>
        );
      }

      case "top_n": {
        // Use LLM-provided options or fall back to defaults
        const presets = (filter.options as number[]) ?? TOP_N_PRESETS;
        return (
          <>
            <SectionLabel>Show Top</SectionLabel>
            <div style={{ display: "flex", alignItems: "center", gap: 4, padding: "8px 12px", flexWrap: "wrap" as const }}>
              {presets.map(n => (
                <button key={n} style={pill(currentTopN === n, isUpdating)} disabled={isUpdating}
                  onClick={() => applyTopN(n)}>
                  {n}
                </button>
              ))}
              <button style={pill(allSelected, isUpdating)} disabled={isUpdating}
                onClick={resetCategories}>
                All
              </button>
            </div>

            <SectionLabel>Categories</SectionLabel>
            <div style={{ maxHeight: 200, overflowY: "auto", padding: "4px 0" }}>
              {allCategories.map(cat => {
                const checked  = activeSet.has(cat);
                const isLast   = checked && activeSet.size === 1;
                return (
                  <label key={cat} style={{
                    display: "flex", alignItems: "center", gap: 8,
                    padding: "5px 12px",
                    cursor: isLast ? "not-allowed" : "pointer",
                    opacity: isLast ? 0.4 : 1,
                    background: checked ? "rgba(99,102,241,0.06)" : "transparent",
                    userSelect: "none" as const,
                  }}>
                    <input type="checkbox" checked={checked} disabled={isLast}
                      onChange={() => toggleCategory(cat)}
                      style={{ accentColor: "var(--primary)", width: 12, height: 12, flexShrink: 0 }} />
                    <span style={{
                      fontSize: "0.72rem",
                      fontWeight: checked ? 600 : 400,
                      color: checked ? "var(--primary, #6366f1)" : "var(--muted)",
                      overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" as const,
                      flex: 1,
                    }}>
                      {cat}
                    </span>
                  </label>
                );
              })}
            </div>
          </>
        );
      }

      case "category":
        return (
          <>
            <SectionLabel>
              Slices
              <button onClick={resetCategories}
                style={{ marginLeft: 8, fontSize: "0.6rem", color: "var(--primary)", background: "none", border: "none", cursor: "pointer", padding: 0 }}>
                Reset
              </button>
            </SectionLabel>
            <div style={{ maxHeight: 220, overflowY: "auto", padding: "4px 0" }}>
              {allCategories.map(cat => {
                const checked = activeSet.has(cat);
                const isLast  = checked && activeSet.size === 1;
                return (
                  <label key={cat} style={{
                    display: "flex", alignItems: "center", gap: 8,
                    padding: "5px 12px",
                    cursor: isLast ? "not-allowed" : "pointer",
                    opacity: isLast ? 0.4 : 1,
                    background: checked ? "rgba(99,102,241,0.06)" : "transparent",
                    userSelect: "none" as const,
                  }}>
                    <input type="checkbox" checked={checked} disabled={isLast}
                      onChange={() => toggleCategory(cat)}
                      style={{ accentColor: "var(--primary)", width: 12, height: 12, flexShrink: 0 }} />
                    <span style={{
                      fontSize: "0.72rem",
                      fontWeight: checked ? 600 : 400,
                      color: checked ? "var(--primary, #6366f1)" : "var(--foreground)",
                    }}>
                      {cat}
                    </span>
                  </label>
                );
              })}
            </div>
          </>
        );

      case "bins": {
        const binOpts = (filter.options as number[]) ?? BIN_OPTIONS;
        return (
          <>
            <SectionLabel>Bin Count</SectionLabel>
            <div style={{ display: "flex", gap: 4, padding: "8px 12px", flexWrap: "wrap" as const }}>
              {binOpts.map(b => (
                <button key={b} style={pill((filterState.bins ?? filter.default_bins ?? 20) === b, isUpdating)}
                  disabled={isUpdating}
                  onClick={() => { onFilterChange({ ...filterState, bins: b }); setOpen(false); }}>
                  {b}
                </button>
              ))}
            </div>
          </>
        );
      }

      case "search":
        return (
          <>
            <SectionLabel>Search rows</SectionLabel>
            <div style={{ padding: "8px 12px" }}>
              <span style={{ fontSize: "0.7rem", color: "var(--muted)" }}>
                Use the search bar inside the table.
              </span>
            </div>
          </>
        );

      default:
        return null;
    }
  };

  return (
    <div ref={ref} style={{ position: "relative", flexShrink: 0 }}>
      {/* ⚙ trigger */}
      <button
        title="Chart filter"
        onClick={() => { if (!isUpdating) setOpen(o => !o); }}
        disabled={isUpdating}
        style={{
          display: "flex", alignItems: "center", justifyContent: "center",
          width: 24, height: 24,
          background: open ? "rgba(0,0,0,0.08)" : isActive ? "rgba(99,102,241,0.1)" : "rgba(0,0,0,0.04)",
          border: isActive ? "1px solid rgba(99,102,241,0.3)" : "1px solid rgba(0,0,0,0.08)",
          borderRadius: 5,
          cursor: isUpdating ? "not-allowed" : "pointer",
          opacity: isUpdating ? 0.5 : 1,
          transition: "all 0.12s",
          color: isActive ? "var(--primary)" : "var(--muted)",
        }}
      >
        <Settings2 size={12} />
      </button>

      {/* Dropdown panel */}
      {open && (
        <div style={{
          position: "absolute",
          top: "calc(100% + 5px)",
          right: 0,
          minWidth: 210,
          maxWidth: 270,
          background: "var(--card, #fff)",
          border: "1px solid rgba(0,0,0,0.1)",
          borderRadius: 10,
          boxShadow: "0 8px 24px rgba(0,0,0,0.13)",
          zIndex: 60,
          overflow: "hidden",
        }}>
          {renderContent()}
        </div>
      )}
    </div>
  );
}
