"use client";
import React from "react";
import { LayoutDashboard, MessageSquare, Database } from "lucide-react";

export interface NavItem {
  icon: React.ElementType;
  label: string;
  href: string;
}

export const DEFAULT_NAV: NavItem[] = [
  { icon: LayoutDashboard, label: "Dashboard", href: "/"          },
  { icon: MessageSquare,   label: "Chat",      href: "/?chat=1"   },
  { icon: Database,        label: "Databases", href: "/databases" },
];

interface SidebarNavProps {
  items: NavItem[];
  isActive: (href: string) => boolean;
  onNavigate: (href: string) => void;
  collapsed: boolean;
}

export function SidebarNav({ items, isActive, onNavigate, collapsed }: SidebarNavProps) {
  return (
    <nav style={{ display: "flex", flexDirection: "column", gap: 2, padding: "12px 10px", flexShrink: 0 }}>
      {items.map(({ icon: Icon, label, href }) => {
        const active = isActive(href);
        return (
          <button
            key={href}
            title={collapsed ? label : undefined}
            onClick={() => onNavigate(href)}
            style={{
              display: "flex", alignItems: "center",
              gap: collapsed ? 0 : 10,
              justifyContent: collapsed ? "center" : "flex-start",
              padding: collapsed ? "10px 0" : "9px 12px",
              borderRadius: 9, border: "none", cursor: "pointer",
              background: active ? "var(--sidebar-active)" : "transparent",
              color: active ? "var(--accent)" : "var(--muted)",
              fontWeight: active ? 600 : 400,
              fontSize: "0.875rem", fontFamily: "inherit",
              transition: "all 0.15s", width: "100%", textAlign: "left",
            }}
            onMouseEnter={e => {
              if (!active) {
                e.currentTarget.style.background = "var(--sidebar-hover)";
                e.currentTarget.style.color = "var(--accent)";
              }
            }}
            onMouseLeave={e => {
              if (!active) {
                e.currentTarget.style.background = "transparent";
                e.currentTarget.style.color = "var(--muted)";
              }
            }}
          >
            <Icon size={18} style={{ flexShrink: 0 }} />
            {!collapsed && <span>{label}</span>}
          </button>
        );
      })}
    </nav>
  );
}
