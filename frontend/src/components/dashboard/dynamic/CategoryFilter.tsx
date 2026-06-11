"use client";
import { useEffect, useRef, useState } from "react";
import { ChevronDown, Filter } from "lucide-react";

interface CategoryFilterProps {
  categories: string[];
  selected: Set<string> | null;   // null = all selected
  onChange: (selected: Set<string> | null) => void;
  disabled?: boolean;
}

export function CategoryFilter({ categories, selected, onChange, disabled = false }: CategoryFilterProps) {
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

  const activeSet: Set<string> = selected ?? new Set(categories);
  const allSelected = selected === null || selected.size === categories.length;
  const noneSelected = selected !== null && selected.size === 0;

  const toggle = (cat: string) => {
    const next = new Set(activeSet);
    if (next.has(cat)) {
      if (next.size <= 1) return; // keep at least 1
      next.delete(cat);
    } else {
      next.add(cat);
    }
    const isAll = next.size === categories.length;
    onChange(isAll ? null : next);
  };

  const selectAll  = () => onChange(null);
  const clearAll   = () => {
    // Keep first item selected
    onChange(new Set([categories[0]]));
  };

  const labelText = allSelected
    ? "All"
    : `${activeSet.size}/${categories.length}`;

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <button
        onClick={() => { if (!disabled) setOpen(o => !o); }}
        disabled={disabled}
        style={{
          display: "flex", alignItems: "center", gap: 4,
          fontSize: "0.6rem", fontWeight: 600,
          color: allSelected ? "var(--muted)" : "var(--primary)",
          background: open ? "rgba(0,0,0,0.07)" : "rgba(0,0,0,0.04)",
          border: allSelected ? "1px solid rgba(0,0,0,0.09)" : "1px solid rgba(99,102,241,0.3)",
          borderRadius: 5, padding: "2px 7px",
          cursor: disabled ? "not-allowed" : "pointer",
          opacity: disabled ? 0.5 : 1,
          transition: "all 0.12s",
          whiteSpace: "nowrap",
        }}
      >
        <Filter size={9} />
        {labelText}
        <ChevronDown size={9} style={{ transform: open ? "rotate(180deg)" : "none", transition: "transform 0.12s" }} />
      </button>

      {open && (
        <div style={{
          position: "absolute", top: "calc(100% + 5px)", right: 0,
          minWidth: 180, maxWidth: 240,
          background: "var(--card, #fff)",
          border: "1px solid rgba(0,0,0,0.1)",
          borderRadius: 9, boxShadow: "0 6px 20px rgba(0,0,0,0.12)",
          zIndex: 60, overflow: "hidden",
        }}>
          {/* Header */}
          <div style={{
            padding: "7px 12px 5px",
            borderBottom: "1px solid rgba(0,0,0,0.06)",
            display: "flex", justifyContent: "space-between", alignItems: "center",
          }}>
            <span style={{ fontSize: "0.64rem", fontWeight: 700, color: "var(--muted)", textTransform: "uppercase", letterSpacing: "0.04em" }}>
              Filter
            </span>
            <div style={{ display: "flex", gap: 6 }}>
              <button
                onClick={selectAll}
                style={{ fontSize: "0.62rem", color: "var(--primary)", background: "none", border: "none", cursor: "pointer", padding: 0, fontWeight: 600 }}
              >
                All
              </button>
              <span style={{ color: "var(--muted)", fontSize: "0.62rem" }}>·</span>
              <button
                onClick={clearAll}
                style={{ fontSize: "0.62rem", color: "var(--muted)", background: "none", border: "none", cursor: "pointer", padding: 0 }}
              >
                Clear
              </button>
            </div>
          </div>

          {/* Category list */}
          <div style={{ maxHeight: 220, overflowY: "auto", padding: "3px 0" }}>
            {categories.map(cat => {
              const checked = activeSet.has(cat);
              const isLast  = checked && activeSet.size === 1;
              return (
                <label
                  key={cat}
                  style={{
                    display: "flex", alignItems: "center", gap: 8,
                    padding: "5px 12px",
                    cursor: isLast ? "not-allowed" : "pointer",
                    opacity: isLast ? 0.45 : 1,
                    background: checked ? "rgba(99,102,241,0.06)" : "transparent",
                    transition: "background 0.1s",
                    userSelect: "none",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={isLast}
                    onChange={() => toggle(cat)}
                    style={{ accentColor: "var(--primary)", width: 12, height: 12, flexShrink: 0, cursor: isLast ? "not-allowed" : "pointer" }}
                  />
                  <span style={{
                    fontSize: "0.72rem",
                    fontWeight: checked ? 600 : 400,
                    color: checked ? "var(--primary, #6366f1)" : "var(--foreground)",
                    overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                  }}>
                    {cat}
                  </span>
                </label>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
