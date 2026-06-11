"use client";

import { useRouter, usePathname } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { SidebarLogo } from "./SidebarLogo";
import { SidebarNav, DEFAULT_NAV } from "./SidebarNav";
import { SidebarUserProfile } from "./SidebarUserProfile";
import ChatHistory from "./ChatHistory";

interface SidebarProps {
  collapsed: boolean;
  onToggle: () => void;
  activeId?: string | null;
  onSelect?: (id: string | null) => void;
  onNewChat?: () => void;
  refreshKey?: number;
  view?: "dashboard" | "chat";
  onViewChange?: (v: "dashboard" | "chat") => void;
}

export default function Sidebar({
  collapsed, onToggle,
  activeId, onSelect, onNewChat, refreshKey,
  view, onViewChange,
}: SidebarProps) {
  const pathname = usePathname();
  const router   = useRouter();
  const { user, logout } = useAuth();

  const handleLogout = () => { logout(); router.replace("/login"); };

  const isActive = (href: string) => {
    if (href === "/")        return pathname === "/" && view !== "chat";
    if (href === "/?chat=1") return pathname === "/" && view === "chat";
    return pathname === href;
  };

  const handleNav = (href: string) => {
    if (href === "/?chat=1") { onViewChange?.("chat"); router.push("/?chat=1"); }
    else if (href === "/")   { onViewChange?.("dashboard"); router.push("/"); }
    else                     { router.push(href); }
  };

  return (
    <aside
      style={{
        width: collapsed ? 72 : 260,
        display: "flex", flexDirection: "column", flexShrink: 0,
        backgroundColor: "var(--sidebar-bg)",
        borderRight: "1px solid var(--card-border)",
        height: "100vh",
        transition: "width 0.25s cubic-bezier(0.4,0,0.2,1)",
        overflow: "hidden",
        cursor: collapsed ? "pointer" : "default",
      }}
      onClick={collapsed ? onToggle : undefined}
    >
      <SidebarLogo
        collapsed={collapsed}
        onCollapse={e => { e.stopPropagation(); onToggle(); }}
      />

      <SidebarNav
        items={DEFAULT_NAV}
        isActive={isActive}
        onNavigate={handleNav}
        collapsed={collapsed}
      />

      <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", borderTop: "1px solid var(--card-border)" }}>
        <ChatHistory
          activeId={activeId ?? null}
          onSelect={onSelect ?? (id => { if (id) router.push(`/?id=${id}`); })}
          onNewChat={onNewChat ?? (() => router.push("/?chat=1"))}
          refreshKey={refreshKey}
          collapsed={collapsed}
        />
      </div>

      {user && (
        <SidebarUserProfile
          user={user}
          collapsed={collapsed}
          onLogout={handleLogout}
        />
      )}
    </aside>
  );
}
