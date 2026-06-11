"use client";
import React from "react";

interface Slice { label: string; pct: number; color: string; }

export function DonutChart({ slices, total = "24.3K" }: { slices: Slice[]; total?: string }) {
  const r = 56, cx = 72, cy = 72, stroke = 16;
  const circumference = 2 * Math.PI * r;
  let offset = -90;

  const arcs = slices.map(s => {
    const dashLen  = (s.pct / 100) * circumference;
    const gap      = circumference - dashLen;
    const rotation = offset;
    offset += (s.pct / 100) * 360;
    return { ...s, dashLen, gap, rotation };
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 12 }}>
      <svg width={144} height={144} viewBox={`0 0 ${cx * 2} ${cy * 2}`}>
        {arcs.map((a, i) => (
          <circle
            key={i} cx={cx} cy={cy} r={r}
            fill="none" stroke={a.color} strokeWidth={stroke}
            strokeDasharray={`${a.dashLen} ${a.gap}`}
            transform={`rotate(${a.rotation} ${cx} ${cy})`}
            strokeLinecap="butt"
            style={{ transition: "stroke-dasharray 0.6s ease" }}
          />
        ))}
        <circle cx={cx} cy={cy} r={r - stroke / 2 - 1} fill="white" />
        <text x={cx} y={cy - 5} textAnchor="middle" fill="var(--muted)" fontSize="8" fontWeight="600" fontFamily="Inter,sans-serif">TOTAL</text>
        <text x={cx} y={cy + 9} textAnchor="middle" fill="var(--foreground)" fontSize="14" fontWeight="800" fontFamily="Inter,sans-serif">{total}</text>
      </svg>

      {/* Legend */}
      <div style={{ width: "100%", display: "flex", flexDirection: "column", gap: 6 }}>
        {slices.map(s => (
          <div key={s.label} style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.73rem" }}>
            <span style={{ width: 9, height: 9, borderRadius: "50%", background: s.color, flexShrink: 0 }} />
            <span style={{ flex: 1, color: "var(--muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.label}</span>
            <span style={{ fontWeight: 700, color: "var(--foreground)" }}>{s.pct}%</span>
          </div>
        ))}
      </div>
    </div>
  );
}
