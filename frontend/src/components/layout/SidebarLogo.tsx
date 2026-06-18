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
            <svg width="22" height="22" viewBox="0 0 256 256" fill="currentColor">
              <path d="M204,36H52A16.01833,16.01833,0,0,0,36,52V204a16.01833,16.01833,0,0,0,16,16H204a16.01833,16.01833,0,0,0,16-16V52A16.01833,16.01833,0,0,0,204,36ZM52,52h76V204H52Z"/>
            </svg>
          </button>
        </>
      )}
    </div>
  );
}
