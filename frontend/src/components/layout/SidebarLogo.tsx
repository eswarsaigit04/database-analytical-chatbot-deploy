"use client";
import React from "react";
import { Sparkles } from "lucide-react";

interface SidebarLogoProps {
  collapsed: boolean;
  onCollapse: (e: React.MouseEvent) => void;
}

export function SidebarLogo({ collapsed, onCollapse }: SidebarLogoProps) {
  const logoIcon = (
    <div style={{
      width: 34, height: 34, borderRadius: 9, flexShrink: 0,
      background: "linear-gradient(135deg, var(--primary) 0%, var(--accent) 100%)",
      display: "flex", alignItems: "center", justifyContent: "center",
      boxShadow: "0 2px 8px var(--primary-glow)",
    }}>
      <Sparkles size={17} color="white" />
    </div>
  );

  return (
    <div style={{
      display: "flex", alignItems: "center",
      justifyContent: collapsed ? "center" : "space-between",
      padding: collapsed ? "0" : "0 14px",
      height: "var(--header-h)", flexShrink: 0,
      borderBottom: "1px solid var(--card-border)",
    }}>
      {collapsed ? (
        logoIcon
      ) : (
        <>
          <div style={{ display: "flex", alignItems: "center", gap: 10, flex: 1, minWidth: 0 }}>
            {logoIcon}
            <div style={{ minWidth: 0 }}>
              <h1 style={{ fontSize: "0.93rem", fontWeight: 800, color: "var(--foreground)", whiteSpace: "nowrap", lineHeight: 1 }}>
                DataQuery AI
              </h1>
              <p style={{ fontSize: "0.67rem", color: "var(--muted-light)", marginTop: 2 }}>
                Personal workspace
              </p>
            </div>
          </div>

          {/* Collapse button — only shown when expanded */}
          <button
            onClick={onCollapse}
            title="Collapse sidebar"
            style={{
              background: "none", border: "none", cursor: "pointer",
              color: "var(--muted)", padding: 6, borderRadius: 8,
              display: "flex", alignItems: "center", justifyContent: "center",
              flexShrink: 0, transition: "all 0.15s",
            }}
          >
            {/* Custom panel-left-close icon */}
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="3" width="18" height="18" rx="2"/>
              <line x1="9" y1="3" x2="9" y2="21"/>
              <polyline points="15 9 9 12 15 15"/>
            </svg>
          </button>
        </>
      )}
    </div>
  );
}
