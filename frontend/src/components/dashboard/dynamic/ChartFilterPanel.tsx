"use client";
import React, { useState, useRef, useEffect } from "react";
import { SlidersHorizontal, ChevronDown, Check, X, BarChart2, TrendingUp, PieChart, Donut, ScatterChart, Search, Palette } from "lucide-react";

export interface ChartFilter {
  yMin: string;
  yMax: string;
  selectedCategories: string[];
  xMode: "intervals" | "custom";
  selectedIntervals: string[];
  xMin: string;
  xMax: string;
  categoryColors?: Record<string, string>;
}

export const AVAILABLE_COLORS = [
  { name: "Indigo", value: "#6366f1" },
  { name: "Emerald", value: "#10b981" },
  { name: "Rose", value: "#f43f5e" },
  { name: "Amber", value: "#f59e0b" },
  { name: "Blue", value: "#3b82f6" },
  { name: "Purple", value: "#a855f7" },
  { name: "Pink", value: "#ec4899" },
  { name: "Cyan", value: "#06b6d4" },
  { name: "Teal", value: "#14b8a6" },
  { name: "Lime", value: "#84cc16" },
  { name: "Orange", value: "#f97316" },
  { name: "Red", value: "#ef4444" },
  { name: "Gray", value: "#6b7280" },
  { name: "Slate", value: "#64748b" },
];

interface ChartFilterPanelProps {
  /** Component id this panel is scoped to */
  componentId: string;
  /** Chart type — panel only renders for supported types */
  chartType: string;
  /** All unique X-axis / category values extracted from chart data */
  xCategories: string[];
  /** Current filter state */
  filter: ChartFilter;
  /** Called when user clicks Apply */
  onApply: (filter: ChartFilter) => void;
  /** Called when user resets */
  onReset: () => void;
  disabled?: boolean;
}

const SUPPORTED_TYPES = new Set(["bar_chart", "line_chart", "pie_chart", "donut_chart", "histogram", "scatter_chart"]);

const TYPE_ICONS: Record<string, React.ReactNode> = {
  bar_chart:   <BarChart2   size={12} />,
  line_chart:  <TrendingUp  size={12} />,
  pie_chart:   <PieChart    size={12} />,
  donut_chart: <Donut       size={12} />,
  histogram:   <BarChart2   size={12} />,
  scatter_chart: <ScatterChart size={12} />,
};

const TYPE_LABELS: Record<string, string> = {
  bar_chart:   "Bar Chart",
  line_chart:  "Line Chart",
  pie_chart:   "Pie Chart",
  donut_chart: "Donut Chart",
  histogram:   "Histogram",
  scatter_chart: "Scatter Chart",
};

function CategoryDropdown({
  categories,
  selected,
  onChange,
  disabled,
}: {
  categories: string[];
  selected: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  const allSelected = selected.length === 0 || selected.length === categories.length;
  const toggle = (val: string) => {
    if (selected.includes(val)) {
      const next = selected.filter(v => v !== val);
      onChange(next.length === categories.length ? [] : next);
    } else {
      const next = [...selected, val];
      onChange(next.length === categories.length ? [] : next);
    }
  };
  const selectAll = () => onChange([]);
  const clearAll  = () => onChange(categories.length ? [categories[0]] : []);

  const label = allSelected
    ? "All categories"
    : selected.length === 1
    ? selected[0]
    : `${selected.length} selected`;

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <button
        onClick={() => !disabled && setOpen(v => !v)}
        disabled={disabled}
        style={{
          width: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "7px 10px",
          borderRadius: 8,
          border: "1.5px solid var(--card-border, rgba(0,0,0,0.1))",
          background: disabled ? "rgba(0,0,0,0.03)" : "var(--card, #fff)",
          fontSize: "0.73rem",
          color: allSelected ? "var(--muted)" : "var(--foreground)",
          cursor: disabled ? "not-allowed" : "pointer",
          gap: 6,
          transition: "border-color 0.15s",
          outline: "none",
        }}
      >
        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", flex: 1, textAlign: "left" }}>
          {label}
        </span>
        <ChevronDown
          size={12}
          style={{ flexShrink: 0, transition: "transform 0.2s", transform: open ? "rotate(180deg)" : "none" }}
          color="var(--muted)"
        />
      </button>

      {open && categories.length > 0 && (
        <div style={{
          position: "absolute",
          top: "calc(100% + 4px)",
          left: 0, right: 0,
          zIndex: 200,
          background: "var(--card, #fff)",
          border: "1.5px solid var(--card-border, rgba(0,0,0,0.1))",
          borderRadius: 10,
          boxShadow: "0 8px 24px rgba(0,0,0,0.12)",
          overflow: "hidden",
          animation: "filterDropIn 0.15s cubic-bezier(0.16,1,0.3,1)",
        }}>
          {/* Select all / clear row */}
          <div style={{
            display: "flex",
            gap: 0,
            borderBottom: "1px solid var(--card-border, rgba(0,0,0,0.07))",
            padding: "4px 6px",
          }}>
            <button
              onClick={selectAll}
              style={{ flex: 1, fontSize: "0.66rem", fontWeight: 600, color: "var(--primary)", background: "none", border: "none", cursor: "pointer", padding: "3px 4px", borderRadius: 4 }}
            >All</button>
            <div style={{ width: 1, background: "var(--card-border, rgba(0,0,0,0.08))", margin: "2px 0" }} />
            <button
              onClick={clearAll}
              style={{ flex: 1, fontSize: "0.66rem", fontWeight: 600, color: "var(--muted)", background: "none", border: "none", cursor: "pointer", padding: "3px 4px", borderRadius: 4 }}
            >Clear</button>
          </div>

          {/* Scrollable list */}
          <div style={{ maxHeight: 180, overflowY: "auto", padding: "4px 0" }}>
            {categories.map(cat => {
              const isChecked = allSelected || selected.includes(cat);
              return (
                <button
                  key={cat}
                  onClick={() => toggle(cat)}
                  style={{
                    width: "100%",
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    padding: "6px 12px",
                    background: "none",
                    border: "none",
                    cursor: "pointer",
                    fontSize: "0.72rem",
                    color: isChecked ? "var(--foreground)" : "var(--muted)",
                    textAlign: "left",
                    transition: "background 0.1s",
                  }}
                  onMouseEnter={e => (e.currentTarget.style.background = "var(--bg, rgba(0,0,0,0.03))")}
                  onMouseLeave={e => (e.currentTarget.style.background = "none")}
                >
                  <span style={{
                    width: 14, height: 14, borderRadius: 4, flexShrink: 0,
                    border: `1.5px solid ${isChecked ? "var(--primary)" : "var(--card-border, rgba(0,0,0,0.2))"}`,
                    background: isChecked ? "var(--primary)" : "transparent",
                    display: "flex", alignItems: "center", justifyContent: "center",
                    transition: "all 0.12s",
                  }}>
                    {isChecked && <Check size={9} color="#fff" strokeWidth={3} />}
                  </span>
                  <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {cat}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

function ColorPickerPopup({
  selectedColor,
  onSave,
  onClose,
}: {
  selectedColor: string | undefined;
  onSave: (color: string | undefined) => void;
  onClose: () => void;
}) {
  const [search, setSearch] = useState("");
  const [localColor, setLocalColor] = useState<string | undefined>(selectedColor);
  const filteredColors = AVAILABLE_COLORS.filter(c => c.name.toLowerCase().includes(search.toLowerCase()));

  return (
    <div style={{
      position: "fixed", zIndex: 3000, top: 0, left: 0, right: 0, bottom: 0,
      background: "rgba(15,23,42,0.55)",
      backdropFilter: "blur(2px)",
      display: "flex", alignItems: "center", justifyContent: "center",
      animation: "fadeIn 0.15s ease-out",
    }} onClick={onClose}>
      <div 
        onClick={e => e.stopPropagation()}
        style={{
          width: 220, background: "var(--card, #fff)",
          border: "1px solid rgba(0,0,0,0.08)", borderRadius: 12,
          boxShadow: "0 20px 40px -8px rgba(0,0,0,0.2), 0 8px 16px -4px rgba(0,0,0,0.1)",
          overflow: "hidden",
          animation: "filterDropIn 0.2s cubic-bezier(0.16,1,0.3,1)",
          display: "flex", flexDirection: "column",
        }}
      >
        <div style={{ padding: 8, borderBottom: "1px solid rgba(0,0,0,0.06)" }}>
        <input 
          type="text" placeholder="Search colors..." autoFocus
          value={search} onChange={e => setSearch(e.target.value)}
          style={{ width: "100%", boxSizing: "border-box", padding: "4px 8px", fontSize: "0.68rem", borderRadius: 6, border: "1px solid rgba(0,0,0,0.1)", outline: "none" }}
        />
      </div>
      <div style={{ maxHeight: 160, overflowY: "auto", padding: "4px 0", display: "grid", gridTemplateColumns: "1fr", gap: 2 }}>
        <button
          onClick={() => setLocalColor(undefined)}
          style={{ display: "flex", alignItems: "center", gap: 6, padding: "6px 12px", background: localColor === undefined ? "rgba(99,102,241,0.08)" : "transparent", border: "none", cursor: "pointer", fontSize: "0.7rem", textAlign: "left", color: localColor === undefined ? "var(--primary)" : "var(--foreground)" }}
        >
          <div style={{ width: 14, height: 14, borderRadius: "50%", border: "1px solid rgba(0,0,0,0.2)", background: "repeating-linear-gradient(45deg, transparent, transparent 3px, rgba(0,0,0,0.1) 3px, rgba(0,0,0,0.1) 6px)" }} />
          <span style={{ fontWeight: localColor === undefined ? 600 : 400 }}>Default</span>
          {localColor === undefined && <Check size={14} style={{ marginLeft: "auto" }} />}
        </button>
        {filteredColors.map(c => (
          <button
            key={c.name}
            onClick={() => setLocalColor(c.value)}
            style={{ display: "flex", alignItems: "center", gap: 6, padding: "6px 12px", background: localColor === c.value ? "rgba(99,102,241,0.08)" : "transparent", border: "none", cursor: "pointer", fontSize: "0.7rem", textAlign: "left", color: localColor === c.value ? "var(--primary)" : "var(--foreground)" }}
          >
            <div style={{ width: 14, height: 14, borderRadius: "50%", background: c.value, border: "1px solid rgba(0,0,0,0.1)" }} />
            <span style={{ fontWeight: localColor === c.value ? 600 : 400 }}>{c.name}</span>
            {localColor === c.value && <Check size={14} style={{ marginLeft: "auto" }} />}
          </button>
        ))}
      </div>
      {/* Footer with Save and Close */}
      <div style={{ padding: "8px", borderTop: "1px solid rgba(0,0,0,0.06)", display: "flex", gap: 6, background: "rgba(0,0,0,0.02)" }}>
        <button
          onClick={() => onClose()}
          style={{ flex: 1, padding: "6px", fontSize: "0.65rem", fontWeight: 600, color: "var(--muted)", background: "var(--card, #fff)", border: "1px solid var(--card-border, rgba(0,0,0,0.1))", borderRadius: 6, cursor: "pointer", transition: "all 0.15s" }}
        >
          Close
        </button>
        <button
          onClick={() => onSave(localColor)}
          style={{ flex: 1, padding: "6px", fontSize: "0.65rem", fontWeight: 600, color: "#fff", background: "var(--primary, #6366f1)", border: "none", borderRadius: 6, cursor: "pointer", transition: "all 0.15s", boxShadow: "0 1px 2px rgba(0,0,0,0.1)" }}
        >
          Save
        </button>
      </div>
    </div>
    </div>
  );
}

function CategoryColorRow({ category, color, onChange, disabled }: { category: string, color: string | undefined, onChange: (val: string | undefined) => void, disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "4px 8px", borderRadius: 6, background: disabled ? "rgba(0,0,0,0.02)" : "var(--card, #fff)", border: "1px solid rgba(0,0,0,0.06)" }}>
      <span style={{ fontSize: "0.7rem", color: disabled ? "var(--muted)" : "var(--foreground)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: 130 }}>{category}</span>
      <div style={{ position: "relative" }}>
        <button
          onClick={() => !disabled && setOpen(!open)}
          disabled={disabled}
          style={{ width: 20, height: 20, borderRadius: "50%", background: color || "repeating-linear-gradient(45deg, transparent, transparent 3px, rgba(0,0,0,0.1) 3px, rgba(0,0,0,0.1) 6px)", border: "1px solid rgba(0,0,0,0.2)", cursor: disabled ? "not-allowed" : "pointer", padding: 0 }}
        />
        {open && !disabled && (
          <ColorPickerPopup 
            selectedColor={color} 
            onSave={(val) => { onChange(val); setOpen(false); }}
            onClose={() => setOpen(false)}
          />
        )}
      </div>
    </div>
  );
}

export function ChartFilterPanel({
  componentId,
  chartType,
  xCategories,
  filter,
  onApply,
  onReset,
  disabled,
}: ChartFilterPanelProps) {
  const [draft, setDraft] = useState<ChartFilter>(filter);

  // Sync draft when external filter resets
  useEffect(() => { setDraft(filter); }, [filter]);

  if (!SUPPORTED_TYPES.has(chartType)) {
    return (
      <div style={{ padding: "14px 16px", color: "var(--muted)", fontSize: "0.72rem", textAlign: "center" }}>
        Filters not available<br />for this chart type
      </div>
    );
  }

  const isHistogram = chartType === "histogram";
  const isScatter = chartType === "scatter_chart";

  const histogramIntervals = React.useMemo(() => {
    if (!isHistogram || xCategories.length === 0) return [];
    const nums = xCategories.map(Number).filter(n => !isNaN(n));
    if (nums.length === 0) return [];
    const min = Math.min(...nums);
    const max = Math.max(...nums);
    if (min === max) return [`${min} - ${max}`];
    
    const intervals: string[] = [];
    const step = (max - min) / 10;
    for (let i = 0; i < 10; i++) {
      const start = min + i * step;
      const end = i === 9 ? max : min + (i + 1) * step;
      // Truncate to 2 decimals for display
      intervals.push(`${parseFloat(start.toFixed(2))} - ${parseFloat(end.toFixed(2))}`);
    }
    return intervals;
  }, [isHistogram, xCategories]);

  const hasChanges =
    draft.yMin !== filter.yMin ||
    draft.yMax !== filter.yMax ||
    draft.xMin !== filter.xMin ||
    draft.xMax !== filter.xMax ||
    draft.xMode !== filter.xMode ||
    JSON.stringify(draft.selectedIntervals.slice().sort()) !==
    JSON.stringify(filter.selectedIntervals.slice().sort()) ||
    JSON.stringify(draft.selectedCategories.slice().sort()) !==
    JSON.stringify(filter.selectedCategories.slice().sort()) ||
    JSON.stringify(draft.categoryColors || {}) !==
    JSON.stringify(filter.categoryColors || {});

  const hasActiveFilters =
    filter.yMin !== "" || filter.yMax !== "" || filter.selectedCategories.length > 0 ||
    filter.selectedIntervals.length > 0 || filter.xMin !== "" || filter.xMax !== "" ||
    Object.keys(filter.categoryColors || {}).length > 0;

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      {/* Panel header */}
      <div style={{
        padding: "13px 16px 10px",
        borderBottom: "1px solid var(--card-border, rgba(0,0,0,0.07))",
        display: "flex",
        alignItems: "center",
        gap: 7,
        flexShrink: 0,
      }}>
        <SlidersHorizontal size={13} color="var(--primary)" />
        <span style={{ fontSize: "0.77rem", fontWeight: 700, color: "var(--foreground)" }}>
          Chart Filters
        </span>
        {hasActiveFilters && (
          <span style={{
            marginLeft: "auto",
            fontSize: "0.62rem", fontWeight: 700,
            color: "var(--primary)",
            background: "var(--primary-bg, rgba(99,102,241,0.08))",
            padding: "2px 7px", borderRadius: 99,
            border: "1px solid rgba(99,102,241,0.2)",
          }}>Active</span>
        )}
      </div>

      {/* Chart type badge */}
      <div style={{ padding: "10px 16px 0" }}>
        <div style={{
          display: "inline-flex", alignItems: "center", gap: 5,
          padding: "4px 9px", borderRadius: 6,
          background: "var(--primary-bg, rgba(99,102,241,0.07))",
          color: "var(--primary)",
          fontSize: "0.67rem", fontWeight: 600,
        }}>
          {TYPE_ICONS[chartType]}
          {TYPE_LABELS[chartType] || chartType}
        </div>
      </div>

      {/* Scrollable filter body */}
      <div style={{ flex: 1, overflowY: "auto", padding: "14px 16px", display: "flex", flexDirection: "column", gap: 18 }}>

        {/* Y-Axis section */}
        {chartType !== "pie_chart" && chartType !== "donut_chart" && (
        <section>
          <div style={{
            fontSize: "0.65rem", fontWeight: 700, letterSpacing: "0.07em",
            textTransform: "uppercase", color: "var(--muted)", marginBottom: 10,
            display: "flex", alignItems: "center", gap: 5,
          }}>
            <div style={{ width: 3, height: 12, borderRadius: 2, background: "var(--primary)" }} />
            Y-Axis Range
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <span style={{ fontSize: "0.67rem", fontWeight: 600, color: "var(--muted)" }}>
                Minimum value
              </span>
              <input
                type="number"
                placeholder="e.g. 0"
                value={draft.yMin}
                onChange={e => setDraft(d => ({ ...d, yMin: e.target.value }))}
                disabled={disabled}
                style={{
                  padding: "7px 10px",
                  borderRadius: 8,
                  border: "1.5px solid var(--card-border, rgba(0,0,0,0.1))",
                  background: disabled ? "rgba(0,0,0,0.03)" : "var(--card, #fff)",
                  fontSize: "0.73rem",
                  color: "var(--foreground)",
                  outline: "none",
                  width: "100%",
                  boxSizing: "border-box",
                  transition: "border-color 0.15s",
                  fontFamily: "inherit",
                }}
                onFocus={e => (e.target.style.borderColor = "var(--primary)")}
                onBlur={e => (e.target.style.borderColor = "var(--card-border, rgba(0,0,0,0.1))")}
              />
            </label>

            <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <span style={{ fontSize: "0.67rem", fontWeight: 600, color: "var(--muted)" }}>
                Maximum value
              </span>
              <input
                type="number"
                placeholder="e.g. 1000"
                value={draft.yMax}
                onChange={e => setDraft(d => ({ ...d, yMax: e.target.value }))}
                disabled={disabled}
                style={{
                  padding: "7px 10px",
                  borderRadius: 8,
                  border: "1.5px solid var(--card-border, rgba(0,0,0,0.1))",
                  background: disabled ? "rgba(0,0,0,0.03)" : "var(--card, #fff)",
                  fontSize: "0.73rem",
                  color: "var(--foreground)",
                  outline: "none",
                  width: "100%",
                  boxSizing: "border-box",
                  transition: "border-color 0.15s",
                  fontFamily: "inherit",
                }}
                onFocus={e => (e.target.style.borderColor = "var(--primary)")}
                onBlur={e => (e.target.style.borderColor = "var(--card-border, rgba(0,0,0,0.1))")}
              />
            </label>

            {/* Y range visual hint */}
            {(draft.yMin !== "" || draft.yMax !== "") && (
              <div style={{
                fontSize: "0.65rem", color: "var(--primary)", fontWeight: 500,
                padding: "4px 8px", borderRadius: 5,
                background: "var(--primary-bg, rgba(99,102,241,0.07))",
              }}>
                Range: {draft.yMin || "−∞"} → {draft.yMax || "+∞"}
              </div>
            )}
          </div>
        </section>
        )}

        {/* X-Axis / Categories section — only shown when categories exist or isScatter */}
        {(xCategories.length > 0 || isScatter) && (
          <section>
            <div style={{
              fontSize: "0.65rem", fontWeight: 700, letterSpacing: "0.07em",
              textTransform: "uppercase", color: "var(--muted)", marginBottom: 10,
              display: "flex", alignItems: "center", gap: 5,
            }}>
              <div style={{ width: 3, height: 12, borderRadius: 2, background: "#10b981" }} />
              {isHistogram ? "X-Axis Intervals" : isScatter ? "X-Axis Range" : chartType === "pie_chart" || chartType === "donut_chart" ? "Categories" : "X-Axis Categories"}
              {!isHistogram && !isScatter && (
                <span style={{ marginLeft: "auto", fontSize: "0.62rem", color: "var(--muted)", fontWeight: 500 }}>
                  {draft.selectedCategories.length === 0 ? "All" : `${draft.selectedCategories.length}/${xCategories.length}`}
                </span>
              )}
            </div>

            {isHistogram && (
              <div style={{ display: "flex", gap: 4, marginBottom: 12, background: "rgba(0,0,0,0.04)", padding: 4, borderRadius: 8 }}>
                <button 
                  onClick={() => setDraft(d => ({ ...d, xMode: "intervals" }))}
                  disabled={disabled}
                  style={{ flex: 1, padding: "4px 8px", fontSize: "0.65rem", fontWeight: 600, border: "none", borderRadius: 6, background: draft.xMode === "intervals" ? "#fff" : "transparent", color: draft.xMode === "intervals" ? "var(--primary)" : "var(--muted)", cursor: disabled ? "not-allowed" : "pointer", boxShadow: draft.xMode === "intervals" ? "0 1px 3px rgba(0,0,0,0.1)" : "none", transition: "all 0.15s" }}
                >Normal Intervals</button>
                <button 
                  onClick={() => setDraft(d => ({ ...d, xMode: "custom" }))}
                  disabled={disabled}
                  style={{ flex: 1, padding: "4px 8px", fontSize: "0.65rem", fontWeight: 600, border: "none", borderRadius: 6, background: draft.xMode === "custom" ? "#fff" : "transparent", color: draft.xMode === "custom" ? "var(--primary)" : "var(--muted)", cursor: disabled ? "not-allowed" : "pointer", boxShadow: draft.xMode === "custom" ? "0 1px 3px rgba(0,0,0,0.1)" : "none", transition: "all 0.15s" }}
                >Custom Ranges</button>
              </div>
            )}

            {isHistogram && draft.xMode === "intervals" && (
              <CategoryDropdown
                categories={histogramIntervals}
                selected={draft.selectedIntervals}
                onChange={cats => setDraft(d => ({ ...d, selectedIntervals: cats }))}
                disabled={disabled}
              />
            )}

            {((isHistogram && draft.xMode === "custom") || isScatter) && (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  <span style={{ fontSize: "0.67rem", fontWeight: 600, color: "var(--muted)" }}>Min X value</span>
                  <input type="number" placeholder="e.g. 0" value={draft.xMin} onChange={e => setDraft(d => ({...d, xMin: e.target.value}))} disabled={disabled} style={{ padding: "7px 10px", borderRadius: 8, border: "1.5px solid var(--card-border, rgba(0,0,0,0.1))", background: disabled ? "rgba(0,0,0,0.03)" : "var(--card, #fff)", fontSize: "0.73rem", color: "var(--foreground)", outline: "none", width: "100%", boxSizing: "border-box", transition: "border-color 0.15s", fontFamily: "inherit" }} onFocus={e => (e.target.style.borderColor = "var(--primary)")} onBlur={e => (e.target.style.borderColor = "var(--card-border, rgba(0,0,0,0.1))")} />
                </label>
                <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  <span style={{ fontSize: "0.67rem", fontWeight: 600, color: "var(--muted)" }}>Max X value</span>
                  <input type="number" placeholder="e.g. 100" value={draft.xMax} onChange={e => setDraft(d => ({...d, xMax: e.target.value}))} disabled={disabled} style={{ padding: "7px 10px", borderRadius: 8, border: "1.5px solid var(--card-border, rgba(0,0,0,0.1))", background: disabled ? "rgba(0,0,0,0.03)" : "var(--card, #fff)", fontSize: "0.73rem", color: "var(--foreground)", outline: "none", width: "100%", boxSizing: "border-box", transition: "border-color 0.15s", fontFamily: "inherit" }} onFocus={e => (e.target.style.borderColor = "var(--primary)")} onBlur={e => (e.target.style.borderColor = "var(--card-border, rgba(0,0,0,0.1))")} />
                </label>
              </div>
            )}

            {!isHistogram && !isScatter && (
              <CategoryDropdown
                categories={xCategories}
                selected={draft.selectedCategories}
                onChange={cats => setDraft(d => ({ ...d, selectedCategories: cats }))}
                disabled={disabled}
              />
            )}

            {isHistogram && draft.xMode === "intervals" && draft.selectedIntervals.length > 0 && (
              <div style={{ marginTop: 6, display: "flex", flexWrap: "wrap", gap: 4 }}>
                {draft.selectedIntervals.slice(0, 3).map(cat => (
                  <span key={cat} style={{ fontSize: "0.62rem", padding: "2px 7px", borderRadius: 99, background: "rgba(16,185,129,0.08)", color: "#059669", border: "1px solid rgba(16,185,129,0.2)", fontWeight: 500, maxWidth: 90, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {cat}
                  </span>
                ))}
                {draft.selectedIntervals.length > 3 && (
                  <span style={{ fontSize: "0.62rem", padding: "2px 7px", borderRadius: 99, background: "rgba(0,0,0,0.05)", color: "var(--muted)", fontWeight: 500 }}>
                    +{draft.selectedIntervals.length - 3}
                  </span>
                )}
              </div>
            )}

            {!isHistogram && !isScatter && draft.selectedCategories.length > 0 && (
              <div style={{ marginTop: 6, display: "flex", flexWrap: "wrap", gap: 4 }}>
                {draft.selectedCategories.slice(0, 3).map(cat => (
                  <span key={cat} style={{ fontSize: "0.62rem", padding: "2px 7px", borderRadius: 99, background: "rgba(16,185,129,0.08)", color: "#059669", border: "1px solid rgba(16,185,129,0.2)", fontWeight: 500, maxWidth: 90, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {cat}
                  </span>
                ))}
                {draft.selectedCategories.length > 3 && (
                  <span style={{ fontSize: "0.62rem", padding: "2px 7px", borderRadius: 99, background: "rgba(0,0,0,0.05)", color: "var(--muted)", fontWeight: 500 }}>
                    +{draft.selectedCategories.length - 3}
                  </span>
                )}
              </div>
            )}
          </section>
        )}

        {/* Colors Section for Bar and Pie Charts */}
        {(chartType === "bar_chart" || chartType === "pie_chart" || chartType === "donut_chart") && xCategories.length > 0 && (
          <section>
            <div style={{
              fontSize: "0.65rem", fontWeight: 700, letterSpacing: "0.07em",
              textTransform: "uppercase", color: "var(--muted)", marginBottom: 10,
              display: "flex", alignItems: "center", gap: 5,
            }}>
              <div style={{ width: 3, height: 12, borderRadius: 2, background: "#ec4899" }} />
              Category Colors
              <span style={{ marginLeft: "auto", fontSize: "0.62rem", color: "var(--muted)", fontWeight: 500 }}>
                {Object.keys(draft.categoryColors || {}).length} set
              </span>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: 180, overflowY: "auto", padding: "2px 0" }}>
              {(draft.selectedCategories.length > 0 ? draft.selectedCategories : xCategories).map(cat => (
                <CategoryColorRow 
                  key={cat} 
                  category={cat} 
                  color={(draft.categoryColors || {})[cat]}
                  disabled={disabled}
                  onChange={(val) => {
                    setDraft(d => {
                      const newColors = { ...(d.categoryColors || {}) };
                      if (val) newColors[cat] = val;
                      else delete newColors[cat];
                      return { ...d, categoryColors: newColors };
                    });
                  }}
                />
              ))}
            </div>
          </section>
        )}
      </div>

      {/* Footer actions */}
      <div style={{
        padding: "12px 16px",
        borderTop: "1px solid var(--card-border, rgba(0,0,0,0.07))",
        display: "flex",
        gap: 6,
        flexShrink: 0,
      }}>
        {hasActiveFilters && (
          <button
            onClick={() => {
              const cleared: ChartFilter = { 
                yMin: "", yMax: "", selectedCategories: [],
                xMode: "intervals", selectedIntervals: [], xMin: "", xMax: "",
                categoryColors: {}
              };
              setDraft(cleared);
              onReset();
            }}
            disabled={disabled}
            style={{
              display: "flex", alignItems: "center", gap: 4,
              padding: "7px 10px", borderRadius: 7,
              border: "1.5px solid var(--card-border, rgba(0,0,0,0.1))",
              background: "none", fontSize: "0.7rem", fontWeight: 600,
              color: "var(--muted)", cursor: disabled ? "not-allowed" : "pointer",
              transition: "all 0.15s", flexShrink: 0,
            }}
            title="Reset all filters"
          >
            <X size={11} /> Clear
          </button>
        )}

        <button
          onClick={() => onApply(draft)}
          disabled={disabled || !hasChanges}
          style={{
            flex: 1,
            padding: "8px 12px", borderRadius: 8,
            border: "none",
            background: hasChanges && !disabled ? "var(--primary)" : "rgba(0,0,0,0.06)",
            color: hasChanges && !disabled ? "#fff" : "var(--muted)",
            fontSize: "0.73rem", fontWeight: 700,
            cursor: hasChanges && !disabled ? "pointer" : "not-allowed",
            transition: "all 0.18s",
            letterSpacing: "0.01em",
          }}
        >
          Apply Changes
        </button>
      </div>

      <style>{`
        @keyframes filterDropIn {
          from { opacity: 0; transform: translateY(-6px) scale(0.97); }
          to   { opacity: 1; transform: translateY(0)    scale(1);    }
        }
        input[type=number]::-webkit-inner-spin-button,
        input[type=number]::-webkit-outer-spin-button { -webkit-appearance: none; }
        input[type=number] { -moz-appearance: textfield; }
      `}</style>
    </div>
  );
}