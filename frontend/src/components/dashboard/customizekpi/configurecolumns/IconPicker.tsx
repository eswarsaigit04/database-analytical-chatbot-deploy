"use client";
import React, { useMemo } from "react";
import iconMap from "@/lib/iconMap.json";

interface Props {
  selectedIcon: string;
  showPicker: boolean;
  onToggle: () => void;
  onSelect: (name: string) => void;
}

export function IconPicker({ selectedIcon, showPicker, onToggle, onSelect }: Props) {
  const groupedIcons = useMemo(() => {
    const groups: Record<string, string[]> = {};
    Object.entries(iconMap).forEach(([name, path]) => {
      const category = (path as string).split("/")[0] || "generic";
      if (!groups[category]) groups[category] = [];
      groups[category].push(name);
    });
    return groups;
  }, []);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <label style={{ fontSize: "0.68rem", fontWeight: 600, color: "var(--muted)" }}>Select Icon</label>
      <div style={{ position: "relative" }}>
        <button
          type="button"
          onClick={onToggle}
          style={{
            display: "flex", alignItems: "center", gap: 8,
            width: "100%", padding: "6px 8px", borderRadius: 6,
            border: "1px solid #cbd5e1", background: "#fff",
            fontSize: "0.72rem", cursor: "pointer",
            textAlign: "left", justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span style={{
              display: "inline-block", width: 14, height: 14,
              backgroundColor: "var(--primary, #6366f1)",
              mask: `url(/kpi/${(iconMap as Record<string, string>)[selectedIcon]}) no-repeat center / contain`,
              WebkitMask: `url(/kpi/${(iconMap as Record<string, string>)[selectedIcon]}) no-repeat center / contain`,
            }} />
            <span style={{ textTransform: "capitalize" }}>{selectedIcon.replace("-", " ")}</span>
          </div>
          <span style={{ fontSize: "0.6rem", color: "var(--muted)" }}>▼</span>
        </button>

        {showPicker && (
          <div style={{
            position: "absolute", top: "100%", left: 0, right: 0, zIndex: 50,
            marginTop: 4, maxHeight: 220, overflowY: "auto",
            background: "#fff", border: "1px solid #cbd5e1", borderRadius: 8,
            boxShadow: "0 10px 15px -3px rgba(0,0,0,0.1), 0 4px 6px -2px rgba(0,0,0,0.05)",
            padding: "8px 10px", display: "flex", flexDirection: "column", gap: 10,
          }}>
            {Object.entries(groupedIcons).map(([cat, icons]) => (
              <div key={cat} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <div style={{
                  fontSize: "0.58rem", fontWeight: 700, color: "var(--muted)",
                  textTransform: "uppercase", letterSpacing: "0.05em",
                  borderBottom: "1px solid rgba(0,0,0,0.04)", paddingBottom: 2,
                }}>
                  {cat}
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(6, 1fr)", gap: 4 }}>
                  {icons.map(iconName => {
                    const isSelected = selectedIcon === iconName;
                    return (
                      <button
                        key={iconName}
                        type="button"
                        title={iconName}
                        onClick={() => onSelect(iconName)}
                        style={{
                          display: "flex", alignItems: "center", justifyContent: "center",
                          padding: 6, borderRadius: 4,
                          border: isSelected ? "1px solid var(--primary, #6366f1)" : "1px solid transparent",
                          background: isSelected ? "rgba(99,102,241,0.08)" : "transparent",
                          color: isSelected ? "var(--primary, #6366f1)" : "#475569",
                          cursor: "pointer", transition: "background 0.15s",
                        }}
                      >
                        <span style={{
                          display: "inline-block", width: 14, height: 14,
                          backgroundColor: "currentColor",
                          mask: `url(/kpi/${(iconMap as Record<string, string>)[iconName]}) no-repeat center / contain`,
                          WebkitMask: `url(/kpi/${(iconMap as Record<string, string>)[iconName]}) no-repeat center / contain`,
                        }} />
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
