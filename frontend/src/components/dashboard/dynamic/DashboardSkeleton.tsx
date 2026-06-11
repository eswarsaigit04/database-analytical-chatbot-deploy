"use client";
import React from "react";

function Shimmer({ width = "100%", height = 24, radius = 6, style = {} }: {
  width?: string | number; height?: number; radius?: number; style?: React.CSSProperties;
}) {
  return (
    <div style={{
      width, height, borderRadius: radius,
      background: "linear-gradient(90deg, var(--card-border) 25%, rgba(0,0,0,0.04) 50%, var(--card-border) 75%)",
      backgroundSize: "200% 100%",
      animation: "shimmer 1.4s infinite",
      ...style,
    }} />
  );
}

function SkeletonKpi() {
  return (
    <div className="card" style={{ padding: "18px 20px", display: "flex", flexDirection: "column", gap: 10 }}>
      <Shimmer width="60%" height={10} />
      <Shimmer width="45%" height={28} radius={4} />
    </div>
  );
}

function SkeletonChart({ height = 260, span = 2 }: { height?: number; span?: number }) {
  return (
    <div className="card" style={{ gridColumn: `span ${span}`, padding: "14px 18px", display: "flex", flexDirection: "column", gap: 12 }}>
      <Shimmer width="40%" height={12} />
      <Shimmer width="100%" height={height} radius={4} />
    </div>
  );
}

export function DashboardSkeleton() {
  return (
    <>
      <style>{`
        @keyframes shimmer {
          0%   { background-position: 200% 0; }
          100% { background-position: -200% 0; }
        }
      `}</style>

      {/* KPI row — 4 cards */}
      {[0, 1, 2, 3].map(i => <SkeletonKpi key={i} />)}

      {/* Full-width chart */}
      <SkeletonChart height={280} span={4} />

      {/* Two medium charts */}
      <SkeletonChart height={240} span={2} />
      <SkeletonChart height={240} span={2} />

      {/* Two more medium charts */}
      <SkeletonChart height={240} span={2} />
      <SkeletonChart height={240} span={2} />
    </>
  );
}
