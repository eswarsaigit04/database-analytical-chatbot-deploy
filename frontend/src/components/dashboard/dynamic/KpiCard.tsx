"use client";
import React from "react";
import { Hash, DollarSign, Percent, TrendingUp, AlertCircle } from "lucide-react";
import iconMap from "../../../lib/iconMap.json";

interface KpiCardProps {
  title: string;
  value?: number | string | null;
  format?: "number" | "currency" | "percent" | "decimal";
  error?: string | null;
  icon?: string;
}

const FORMAT_META: Record<string, { icon: React.ReactNode; iconClass: string }> = {
  currency: { icon: <DollarSign size={14} />, iconClass: "stat-icon-success" },
  percent:  { icon: <Percent     size={14} />, iconClass: "stat-icon-amber"   },
  decimal:  { icon: <TrendingUp  size={14} />, iconClass: "stat-icon-purple"  },
  number:   { icon: <Hash        size={14} />, iconClass: "stat-icon-primary" },
};

function formatValue(value: number | string | null | undefined, format: KpiCardProps["format"]): string {
  if (value === null || value === undefined) return "—";
  const num = typeof value === "string" ? parseFloat(value) : value;
  if (isNaN(num as number)) return String(value);
  switch (format) {
    case "currency":
      return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(num as number);
    case "percent":
      return `${(num as number).toFixed(1)}%`;
    case "decimal":
      return (num as number).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    default:
      return (num as number).toLocaleString("en-US", { maximumFractionDigits: 0 });
  }
}

export function KpiCard({ title, value, format = "number", error, icon }: KpiCardProps) {
  const meta = FORMAT_META[format ?? "number"] ?? FORMAT_META.number;

  return (
    <div className="stat-card" style={{ height: "100%" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 10 }}>
        <div className={`stat-card-icon ${meta.iconClass}`}>
          {icon && (iconMap as Record<string, string>)[icon] ? (
            <span style={{
              display: "inline-block",
              width: 14, height: 14,
              backgroundColor: "currentColor",
              mask: `url(/kpi/${(iconMap as Record<string, string>)[icon]}) no-repeat center / contain`,
              WebkitMask: `url(/kpi/${(iconMap as Record<string, string>)[icon]}) no-repeat center / contain`
            }} />
          ) : (
            meta.icon
          )}
        </div>
      </div>

      <div className="stat-label">{title}</div>

      {error ? (
        <div
          title="Data temporarily unavailable"
          style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--muted)", fontSize: "0.78rem", marginTop: 6, cursor: "help" }}
        >
          <AlertCircle size={13} />
          <span>Unavailable</span>
        </div>
      ) : (
        <div className="stat-value" style={{ marginTop: 4 }}>
          {formatValue(value, format)}
        </div>
      )}
    </div>
  );
}
