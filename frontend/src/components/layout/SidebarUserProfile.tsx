"use client";
import { useState } from "react";
import { LogOut, ChevronUp, ChevronDown, Settings } from "lucide-react";
import { useRouter, usePathname } from "next/navigation";
import { Avatar } from "@/components/ui/Avatar";

interface User { name: string; email: string; org_name?: string; }

interface SidebarUserProfileProps {
  user: User;
  collapsed: boolean;
  onLogout: () => void;
}

export function SidebarUserProfile({ user, collapsed, onLogout }: SidebarUserProfileProps) {
  const [open, setOpen] = useState(false);
  const router   = useRouter();
  const pathname = usePathname();
  const isSettingsActive = pathname === "/settings";

  return (
    <div style={{
      padding: collapsed ? "10px 6px" : "10px 12px",
      borderTop: "1px solid var(--card-border)", flexShrink: 0,
      background: "rgba(248,250,252,0.8)",
    }}>
      {/* User row */}
      <div style={{ position: "relative" }}>
        <div
          onClick={() => setOpen(v => !v)}
          style={{
            display: "flex", alignItems: "center",
            gap: collapsed ? 0 : 9, justifyContent: collapsed ? "center" : "flex-start",
            padding: "8px", borderRadius: 10, cursor: "pointer",
            background: open ? "var(--primary-bg)" : "transparent",
            transition: "background 0.2s",
          }}
          onMouseEnter={e => { if (!open) e.currentTarget.style.background = "var(--sidebar-hover)"; }}
          onMouseLeave={e => { if (!open) e.currentTarget.style.background = "transparent"; }}
        >
          <Avatar name={user.name} size={32} />
          {!collapsed && (
            <div style={{ flex: 1, minWidth: 0 }}>
              <p style={{ fontSize: "0.82rem", fontWeight: 700, margin: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {user.name}
              </p>
              <p style={{ fontSize: "0.65rem", color: "var(--muted)", margin: 0 }}>
                Pro · {user.org_name}
              </p>
            </div>
          )}
          {!collapsed && (open ? <ChevronDown size={13} color="var(--muted)" /> : <ChevronUp size={13} color="var(--muted)" />)}
        </div>

        {/* Profile popup */}
        {open && (
          <div style={{
            position: "absolute",
            bottom: collapsed ? 0 : "calc(100% + 8px)",
            left: collapsed ? "calc(100% + 8px)" : 0,
            width: collapsed ? 200 : "100%",
            background: "var(--card-bg)", border: "1px solid var(--card-border)",
            borderRadius: 12, padding: "8px",
            boxShadow: "0 8px 24px rgba(0,0,0,0.12)", zIndex: 100,
          }}>
            <div style={{ padding: "8px 10px", borderBottom: "1px solid var(--card-border)", marginBottom: 4 }}>
              <p style={{ fontSize: "0.85rem", fontWeight: 700, margin: 0 }}>{user.name}</p>
              <p style={{ fontSize: "0.72rem", color: "var(--muted)", margin: 0, wordBreak: "break-all" }}>{user.email}</p>
            </div>
            <button
              onClick={() => { setOpen(false); router.push("/settings"); }}
              style={{
                width: "100%", padding: "9px 10px", borderRadius: 8,
                background: isSettingsActive ? "var(--sidebar-active)" : "transparent",
                color: isSettingsActive ? "var(--accent)" : "var(--foreground)",
                border: "none", cursor: "pointer", fontSize: "0.82rem", fontWeight: 500,
                display: "flex", alignItems: "center", gap: 8, fontFamily: "inherit",
                transition: "background 0.15s",
              }}
              onMouseEnter={e => { if (!isSettingsActive) e.currentTarget.style.background = "var(--sidebar-hover)"; }}
              onMouseLeave={e => { if (!isSettingsActive) e.currentTarget.style.background = "transparent"; }}
            >
              <Settings size={14} /> Settings
            </button>
            <button
              onClick={onLogout}
              style={{
                width: "100%", padding: "9px 10px", borderRadius: 8,
                background: "transparent", color: "var(--danger)",
                border: "none", cursor: "pointer", fontSize: "0.82rem", fontWeight: 600,
                display: "flex", alignItems: "center", gap: 8, fontFamily: "inherit",
                transition: "background 0.15s",
              }}
              onMouseEnter={e => e.currentTarget.style.background = "rgba(239,68,68,0.06)"}
              onMouseLeave={e => e.currentTarget.style.background = "transparent"}
            >
              <LogOut size={14} /> Sign Out
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
