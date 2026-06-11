"use client";
import React from "react";
import { AlertCircle, Edit2 } from "lucide-react";
import type { DashboardComponentSize } from "@/lib/types";

interface DynamicChartProps {
  title: string;
  plotly_html?: string;
  size: DashboardComponentSize;
  error?: string | null;
  onEdit?: () => void;
}

const HEIGHT: Record<DashboardComponentSize, number> = {
  small:  220,
  medium: 280,
  large:  340,
};

function toFriendlyError(raw?: string | null): string {
  if (!raw) return "No data available";
  const r = raw.toLowerCase();
  if (r.includes("no data") || r.includes("empty"))          return "No data available for this chart";
  if (r.includes("chart generation") || r.includes("plotly")) return "Chart could not be rendered";
  if (r.includes("no sql") || r.includes("sql"))              return "Data temporarily unavailable";
  if (r.includes("column") || r.includes("alias"))            return "Data format mismatch — try refreshing";
  return "Data temporarily unavailable";
}

function injectTheme(html: string): string {
  const style = `<style>
    html, body { margin:0; padding:0; background:transparent !important; overflow:hidden; width:100%; height:100%; }
    .plotly-graph-div { width:100% !important; height:100vh !important; }
  </style>`;
  if (html.includes("</head>")) return html.replace("</head>", `${style}</head>`);
  return style + html;
}

export function DynamicChart({
  title,
  plotly_html,
  size,
  error,
  onEdit,
}: DynamicChartProps) {
  const height = HEIGHT[size] ?? 280;

  return (
    <div style={{ display: "flex", height: "100%", position: "relative" }}>
      {/* ── Main chart card ──────────────────────────────────────────────── */}
      <div
        className="card"
        style={{
          padding: 0,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
          height: "100%",
          flex: 1,
          position: "relative",
        }}
      >
        {/* Card header */}
        <div style={{
          padding: "14px 18px 0",
          fontSize: "0.78rem",
          fontWeight: 700,
          color: "var(--foreground)",
          flexShrink: 0,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
        }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <span>{title}</span>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
            {/* Edit chart type button */}
            {onEdit && (
              <button
                onClick={onEdit}
                style={{
                  background: "none",
                  border: "none",
                  cursor: "pointer",
                  color: "var(--muted)",
                  padding: "4px",
                  borderRadius: "4px",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  transition: "all 0.2s",
                }}
                onMouseEnter={e => {
                  e.currentTarget.style.backgroundColor = "rgba(0,0,0,0.05)";
                  e.currentTarget.style.color = "var(--primary)";
                }}
                onMouseLeave={e => {
                  e.currentTarget.style.backgroundColor = "transparent";
                  e.currentTarget.style.color = "var(--muted)";
                }}
                title="Edit Chart Type"
              >
                <Edit2 size={13} />
              </button>
            )}
          </div>
        </div>

        {/* Chart area */}
        {error || !plotly_html ? (
          <div style={{
            flex: 1, display: "flex", alignItems: "center",
            justifyContent: "center", gap: 8,
            color: "var(--muted)", fontSize: "0.78rem", padding: 24,
          }}>
            <AlertCircle size={15} />
            <span>{toFriendlyError(error)}</span>
          </div>
        ) : (
          <div style={{ flex: 1, minHeight: height, width: "100%" }}>
            <iframe
              srcDoc={injectTheme(plotly_html)}
              style={{ width: "100%", height: "100%", border: "none", display: "block" }}
              title={title}
              sandbox="allow-scripts"
            />
          </div>
        )}
      </div>
    </div>
  );
}