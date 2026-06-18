"use client";
import React from "react";
import { Edit2, AlertCircle, RefreshCw } from "lucide-react";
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
  if (!plotly_html && !error) return null;

  const height = HEIGHT[size] ?? 280;

  return (
    <div style={{ display: "flex", height: "100%", position: "relative" }}>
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

        {/* Chart area — error state or iframe */}
        <div style={{ flex: 1, minHeight: height, width: "100%" }}>
          {error ? (
            <div style={{
              width: "100%", height: "100%", minHeight: height,
              display: "flex", flexDirection: "column",
              alignItems: "center", justifyContent: "center",
              gap: 10, padding: "24px 20px",
            }}>
              <div style={{
                width: 38, height: 38, borderRadius: 12,
                background: "rgba(245,158,11,0.1)",
                display: "flex", alignItems: "center", justifyContent: "center",
              }}>
                <AlertCircle size={18} color="#d97706" />
              </div>
              <p style={{
                fontSize: "0.75rem", fontWeight: 600,
                color: "var(--muted)", textAlign: "center",
                margin: 0, maxWidth: 220, lineHeight: 1.5,
              }}>
                {error}
              </p>
              {onEdit && (
                <button
                  onClick={onEdit}
                  style={{
                    display: "flex", alignItems: "center", gap: 5,
                    fontSize: "0.7rem", fontWeight: 600,
                    color: "var(--primary)", background: "var(--primary-bg)",
                    border: "none", borderRadius: 6, padding: "5px 10px",
                    cursor: "pointer",
                  }}
                >
                  <RefreshCw size={11} />
                  Change chart type
                </button>
              )}
            </div>
          ) : (
            <iframe
              srcDoc={injectTheme(plotly_html!)}
              style={{ width: "100%", height: "100%", border: "none", display: "block" }}
              title={title}
              sandbox="allow-scripts"
            />
          )}
        </div>
      </div>
    </div>
  );
}